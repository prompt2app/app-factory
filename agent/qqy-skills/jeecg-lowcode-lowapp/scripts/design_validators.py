# -*- coding: utf-8 -*-
"""
表单设计 JSON 保存前校验（desformDesignJson 整单保存前的「闸门」）。

与前端设计器保存校验一致（核对 2026-10-28）：
- 业务规则：算子词表 + 各字段可用算子、动作类型、valueType 只有 fixed/field；
  运行态遇到未知算子会直接跳过（AND 条件因此恒真）
- 填报通知：enableNotice 时 noticeType / noticeReceiver 必填
- 打印设置：allowJmReport 时 jmReportURL 必填
- 基础校验：重复 model（子表列不参与重复统计）、可设为标题的字段类型

用法:
    from design_validators import validate_design
    errors, warnings = validate_design(design_json)      # design_json 可为 dict 或 JSON 字符串
    # errors 非空 = 保存后前端会报错/规则静默失效；warnings = 可保存但大概率不是你想要的

单项入口:
    validate_biz_rules(design, biz_rule_config=None) -> (errors, warnings)
    validate_form_config(config)                     -> (errors, warnings)
    validate_design_basic(design)                    -> (errors, warnings)
    check_js_syntax(code)                            -> None（通过/无 node）| str（语法错误信息）

命令行:
    python3 design_validators.py <design.json>
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    from query_rule_map import available_rules, RULE_ORDER, RULE_LABELS
except ImportError:  # 从其它目录 import 本模块时，把本文件所在目录加进 sys.path 再试
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from query_rule_map import available_rules, RULE_ORDER, RULE_LABELS


# ============================================================
# 常量（与前端保持一致）
# ============================================================

# 的全部动作类型
ACTION_TYPES = (
    'SHOW', 'HIDE', 'EDIT', 'READONLY', 'REQUIRED',
    'SHOW_TAB_PANE', 'HIDE_TAB_PANE', 'MESSAGE', 'LOCK', 'CLEAN_VALUE',
)
# 动作 value 是字段 model 数组的类型
MODEL_ACTION_TYPES = ('SHOW', 'HIDE', 'EDIT', 'READONLY', 'REQUIRED', 'CLEAN_VALUE')
# 动作 value 是 "tabsModel.paneName" 数组的类型
TAB_ACTION_TYPES = ('SHOW_TAB_PANE', 'HIDE_TAB_PANE')
# 只有 SHOW/HIDE 可以选容器与静态组件
CONTAINER_OK_ACTION_TYPES = ('SHOW', 'HIDE')

#：业务规则只有 fixed / field 两种值类型
VALUE_TYPES = ('fixed', 'field')
# 无值算子（value 传 []）
NO_VALUE_RULES = ('EMPTY', 'NOT_EMPTY', 'VALUE_CHANGE')
# 条件关系
MATCH_TYPES = ('AND', 'OR')

# widgetUtils.js notValueTypes（非储值字段）
NOT_VALUE_TYPES = ('grid', 'card', 'tabs', 'text', 'divider', 'button', 'buttons', 'sub-table-design')
# 业务规则条件/动作下拉里被排除的类型（generateWidgets）
RULE_EXCLUDE_TYPES = ('barcode', 'capital-money', 'color')

# titleFieldTypes（允许设为标题的字段）
TITLE_FIELD_TYPES = (
    'input', 'textarea', 'number', 'integer', 'money', 'radio', 'checkbox', 'date', 'time', 'select',
    'phone', 'email', 'area-linkage', 'capital-money', 'text-compose', 'auto-number', 'formula',
    'table-dict', 'select-tree', 'select-user', 'select-depart', 'select-depart-post', 'link-record',
    'link-field', 'oa-sign-holiday-select',
)

# 通知方式 / 通知模式枚举
NOTICE_TYPES = ('system', 'email', 'wechat_enterprise', 'dingtalk')
NOTICE_MODES = ('external', 'always')


# ============================================================
# 设计 JSON 遍历
# ============================================================

def _as_design(design_json_or_dict):
    """把 JSON 字符串 / dict 统一成 dict；None/空串返回空 dict"""
    if design_json_or_dict is None:
        return {}
    if isinstance(design_json_or_dict, (str, bytes)):
        text = design_json_or_dict.decode('utf-8') if isinstance(design_json_or_dict, bytes) \
            else design_json_or_dict
        return json.loads(text) if text.strip() else {}
    return design_json_or_dict


def iter_widgets(items, parent=None, sub_table=None):
    """递归遍历设计 list，逐个产出 (widget, parent, sub_table)。

    与前端 utils.recursiveAllWidget 一致：先进容器内部（grid/sub-table 的 columns[].list、
    card 的 list、tabs 的 panes[].list），再产出容器自身。不依赖 isContainer 标志，按结构识别，
    兼容脚本生成的设计 JSON。

    Args:
        items:     控件数组
        parent:    父容器 widget（顶层为 None）
        sub_table: 所在的 sub-table-design 控件（不在子表内为 None）
    """
    for item in items or []:
        if not isinstance(item, dict):
            continue
        wtype = item.get('type')
        # 子表内的列：sub_table 记为该子表
        inner_sub = item if wtype == 'sub-table-design' else sub_table
        if isinstance(item.get('columns'), list):
            for col in item['columns']:
                if isinstance(col, dict):
                    for x in iter_widgets(col.get('list'), item, inner_sub):
                        yield x
        if wtype == 'tabs' and isinstance(item.get('panes'), list):
            for pane in item['panes']:
                if isinstance(pane, dict):
                    for x in iter_widgets(pane.get('list'), item, inner_sub):
                        yield x
        elif isinstance(item.get('list'), list):
            for x in iter_widgets(item['list'], item, inner_sub):
                yield x
        yield item, parent, sub_table


def _index_widgets(design):
    """建立 model 索引。

    Returns:
        main:     {model: widget}，主表字段（含容器、一对一子表字段、子表整体）
        sub_cols: {model: (widget, sub_table)}，子表内的列
    """
    main, sub_cols = {}, {}
    for w, _parent, sub in iter_widgets(design.get('list')):
        m = w.get('model')
        if not m:
            continue
        if sub is not None:
            sub_cols.setdefault(m, (w, sub))
        else:
            main.setdefault(m, w)
    return main, sub_cols


def _wname(w):
    """控件的人类可读名称"""
    return '%s(%s)' % (w.get('name') or w.get('type'), w.get('model'))


# ============================================================
# 业务规则
# ============================================================

def _check_model_ref(model, main, sub_cols, where, errors):
    """检查一个字段引用：存在于设计中、且不是子表列。返回主表 widget 或 None"""
    if not isinstance(model, str) or not model:
        errors.append('%s：字段 model 为空' % where)
        return None
    if model.startswith('$') or model.endswith('$'):
        errors.append('%s：字段引用「%s」不能带 $ 包裹，业务规则里写裸 model' % (where, model))
        return None
    if model in main:
        return main[model]
    if model in sub_cols:
        sub = sub_cols[model][1]
        errors.append('%s：「%s」是子表「%s」内的列，业务规则不支持引用子表列（只能引用子表整体 %s）'
                      % (where, model, sub.get('name'), sub.get('model')))
        return None
    if '.' in model:
        head = model.split('.', 1)[0]
        hw = main.get(head)
        if hw is not None and hw.get('type') == 'sub-table-design':
            errors.append('%s：「%s」是子表列写法，业务规则不支持引用子表列' % (where, model))
            return None
    errors.append('%s：字段「%s」在设计中不存在（已删除或写错 model）' % (where, model))
    return None


def _rule_label(rule, i):
    """规则的定位标签：优先用名称（名称稳定，不随插入新规则变化），无名称时用序号"""
    name = rule.get('name') if isinstance(rule, dict) else None
    if name:
        return '业务规则「%s」' % name
    return '业务规则[%d]' % i


def _check_condition(cond, label, j, main, sub_cols, errors, warnings):
    """校验单个条件项"""
    where = '%s 条件%d' % (label, j + 1)
    if not isinstance(cond, dict):
        errors.append('%s：条件项必须是对象' % where)
        return
    model = cond.get('model')
    w = _check_model_ref(model, main, sub_cols, where, errors)
    rule = cond.get('rule')
    # 算子名必须在词表内：未知算子运行态直接 continue，AND 条件会「恒真」
    if rule not in RULE_ORDER:
        errors.append('%s：算子「%s」不在词表内（未知算子运行态被跳过，AND 时条件恒真）。可用词表：%s'
                      % (where, rule, ', '.join(RULE_ORDER)))
        rule_ok = False
    else:
        rule_ok = True
    # 算子是否适用于条件字段类型（设计器下拉同款过滤）
    if w is not None and rule_ok:
        wtype = w.get('type')
        if wtype in RULE_EXCLUDE_TYPES or (wtype == 'link-field'
                                           and (w.get('options') or {}).get('saveType') == 'view'):
            warnings.append('%s：%s 类型字段不会出现在设计器条件下拉中，设计器里无法回显编辑'
                            % (where, _wname(w)))
        allowed = available_rules(wtype, w.get('options') or {}, is_sub_table=bool(w.get('isSubTable')))
        if rule not in allowed:
            errors.append('%s：算子 %s(%s) 不适用于 %s [%s]，可用：%s'
                          % (where, rule, RULE_LABELS.get(rule, ''), _wname(w), wtype,
                             ', '.join(allowed) or '无'))
    # valueType 只能 fixed / field（缺省按 fixed 处理）
    vt = cond.get('valueType', 'fixed')
    if vt not in VALUE_TYPES:
        errors.append('%s：valueType「%s」非法，业务规则只支持 fixed / field（system 会被当字面字符串比较）'
                      % (where, vt))
    value = cond.get('value')
    if value is not None and not isinstance(value, list):
        errors.append('%s：value 必须是数组（无值算子传 []）' % where)
        return
    values = [v for v in (value or []) if v not in (None, '')]
    if rule in NO_VALUE_RULES:
        return
    if not values:
        # 运行态 filterRuleConfig 会丢弃空值条件
        warnings.append('%s：算子 %s 需要比较值，但 value 为空，运行态会丢弃该条件' % (where, rule))
        return
    if vt == 'field':
        ref = values[0]
        if not isinstance(ref, str):
            errors.append('%s：valueType=field 时 value[0] 必须是字段 model 字符串' % where)
            return
        rw = _check_model_ref(ref, main, sub_cols, where + ' 比较字段', errors)
        if len(values) > 1:
            warnings.append('%s：valueType=field 只取第一个字段 %s，其余被忽略' % (where, ref))
        # 关联记录之间只能和同 sourceCode 的关联记录比较
        if w is not None and rw is not None \
                and 'link-record' in (w.get('type'), rw.get('type')):
            s1 = (w.get('options') or {}).get('sourceCode')
            s2 = (rw.get('options') or {}).get('sourceCode')
            if w.get('type') != rw.get('type') or s1 != s2:
                warnings.append('%s：关联记录字段只能与同 sourceCode 的关联记录字段比较（%s vs %s）'
                                % (where, _wname(w), _wname(rw)))


def _check_action(act, label, j, main, sub_cols, errors, warnings):
    """校验单个动作项"""
    where = '%s 动作%d' % (label, j + 1)
    if not isinstance(act, dict):
        errors.append('%s：动作项必须是对象' % where)
        return
    atype = act.get('type')
    if atype not in ACTION_TYPES:
        errors.append('%s：动作类型「%s」非法，可用：%s' % (where, atype, ', '.join(ACTION_TYPES)))
        return
    value = act.get('value')
    if atype == 'MESSAGE':
        if not isinstance(value, str):
            errors.append('%s：MESSAGE 的 value 必须是字符串（错误提示文字）' % where)
        elif not value.strip():
            warnings.append('%s：MESSAGE 提示文字为空，运行态会丢弃该动作' % where)
        return
    if atype == 'LOCK':
        if value not in (None, []):
            warnings.append('%s：LOCK 的 value 应为 []' % where)
        return
    if not isinstance(value, list):
        errors.append('%s：%s 的 value 必须是数组' % (where, atype))
        return
    if not value:
        warnings.append('%s：%s 未选择任何目标，运行态会丢弃该动作' % (where, atype))
        return
    if atype in TAB_ACTION_TYPES:
        for v in value:
            if not isinstance(v, str) or v.count('.') != 1:
                errors.append('%s：%s 的目标「%s」格式应为 tabsModel.paneName' % (where, atype, v))
                continue
            tabs_model, pane_name = v.split('.', 1)
            tw = main.get(tabs_model)
            if tw is None or tw.get('type') != 'tabs':
                errors.append('%s：%s 的目标「%s」中 tabs「%s」不存在' % (where, atype, v, tabs_model))
                continue
            names = [p.get('name') for p in (tw.get('panes') or []) if isinstance(p, dict)]
            if pane_name not in names:
                errors.append('%s：%s 的目标「%s」中页签 name「%s」不存在（可用：%s；注意是 pane.name 不是 label）'
                              % (where, atype, v, pane_name, ', '.join(map(str, names))))
        return
    # 普通字段动作
    for v in value:
        tw = _check_model_ref(v, main, sub_cols, '%s %s 目标' % (where, atype), errors)
        if tw is None:
            continue
        ttype = tw.get('type')
        if atype not in CONTAINER_OK_ACTION_TYPES and ttype in NOT_VALUE_TYPES \
                and ttype != 'sub-table-design':
            warnings.append('%s：%s 只能作用于有值字段，%s [%s] 不会生效'
                            % (where, atype, _wname(tw), ttype))


def validate_biz_rules(design_json_or_dict, biz_rule_config=None):
    """校验业务规则 bizRuleConfig。

    Args:
        design_json_or_dict: 设计 JSON（dict 或字符串），用于查找字段
        biz_rule_config:     规则数组；None 时取 design['config']['bizRuleConfig']

    Returns:
        (errors, warnings) 两个字符串列表
    """
    design = _as_design(design_json_or_dict)
    if biz_rule_config is None:
        biz_rule_config = (design.get('config') or {}).get('bizRuleConfig')
    errors, warnings = [], []
    if biz_rule_config in (None, []):
        return errors, warnings
    if not isinstance(biz_rule_config, list):
        errors.append('bizRuleConfig 必须是数组')
        return errors, warnings
    main, sub_cols = _index_widgets(design)
    for i, rule in enumerate(biz_rule_config):
        label = _rule_label(rule, i)
        if not isinstance(rule, dict):
            errors.append('%s：规则必须是对象' % label)
            continue
        if not rule.get('name'):
            warnings.append('%s：缺少规则名称 name（设计器抽屉里必填）' % label)
        mt = rule.get('matchType', 'AND')
        if mt not in MATCH_TYPES:
            errors.append('%s：matchType「%s」非法，只能是 AND / OR' % (label, mt))
        conds = rule.get('rules')
        acts = rule.get('actions')
        if not isinstance(conds, list) or not conds:
            warnings.append('%s：没有条件（rules 为空），运行态整条跳过' % label)
            conds = conds if isinstance(conds, list) else []
        if not isinstance(acts, list) or not acts:
            warnings.append('%s：没有动作（actions 为空），运行态整条跳过' % label)
            acts = acts if isinstance(acts, list) else []
        for j, c in enumerate(conds):
            _check_condition(c, label, j, main, sub_cols, errors, warnings)
        for j, a in enumerate(acts):
            _check_action(a, label, j, main, sub_cols, errors, warnings)
    return errors, warnings


# ============================================================
# 表单设置（填报通知 / 打印）
# ============================================================

def _csv_items(v):
    """把逗号分隔字符串或数组统一成非空字符串列表"""
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        return [x.strip() for x in v.split(',') if x.strip()]
    return []


def validate_form_config(config):
    """校验表单设置（config 层）。

    - 填报通知：enableNotice=True 时 noticeType、noticeReceiver 必填
    - 打印设置：allowJmReport=True 时 jmReportURL 必填

    Returns:
        (errors, warnings)
    """
    errors, warnings = [], []
    config = config or {}
    if config.get('enableNotice'):
        types = _csv_items(config.get('noticeType'))
        if not types:
            errors.append('填报通知：enableNotice=true 时必须选择一种通知方式 noticeType（%s）'
                          % ' / '.join(NOTICE_TYPES))
        else:
            bad = [t for t in types if t not in NOTICE_TYPES]
            if bad:
                warnings.append('填报通知：未知的通知方式 %s（可用：%s）' % (', '.join(bad), ', '.join(NOTICE_TYPES)))
        if not _csv_items(config.get('noticeReceiver')):
            errors.append('填报通知：enableNotice=true 时必须填写通知接收人 noticeReceiver（逗号分隔 username）')
        mode = config.get('noticeMode', 'external')
        if mode not in NOTICE_MODES:
            warnings.append('填报通知：noticeMode「%s」非法（可用：%s）' % (mode, ', '.join(NOTICE_MODES)))
    if config.get('allowJmReport'):
        url = config.get('jmReportURL')
        if not isinstance(url, str) or not url.strip():
            errors.append('打印设置：allowJmReport=true 时积木报表地址 jmReportURL 必须填写')
    return errors, warnings


# ============================================================
# 基础校验（标题字段、重复 model）
# ============================================================

def _can_be_title(w):
    """widgetUtils.checkSetTitleField + autoSetField 对 link-field 的额外判断"""
    wtype = w.get('type')
    if wtype not in TITLE_FIELD_TYPES:
        return False
    opts = w.get('options') or {}
    if wtype == 'link-record':
        return opts.get('showMode') == 'single'
    if wtype == 'link-field':
        return opts.get('saveType') == 'save'
    return True


def validate_design_basic(design):
    """基础校验：非空、无重复 model、标题字段可用（widgetUtils.getSaveJson 同款）。

    - 重复 model：子表内的列不参与统计（与前端一致）；同一子表内列 model 重复额外给 warning
    - 标题字段：config.titleField 指向的控件不存在时，前端会自动挑第一个可设为标题的字段，
      脚本保存不会 → warning；整张表没有任何可设为标题的字段 → error

    Returns:
        (errors, warnings)
    """
    design = _as_design(design)
    errors, warnings = [], []
    items = design.get('list')
    if not isinstance(items, list) or not items:
        errors.append('设计 list 为空，无法保存空表单')
        return errors, warnings

    counts, sub_counts = {}, {}
    for w, _parent, sub in iter_widgets(items):
        m, k = w.get('model'), w.get('key')
        if not m or not k:
            continue
        if sub is not None:
            sk = (sub.get('model'), m)
            sub_counts[sk] = sub_counts.get(sk, 0) + 1
        else:
            counts.setdefault(m, []).append(w)
    for m, ws in counts.items():
        if len(ws) > 1:
            errors.append('字段标识 model「%s」重复 %d 次（%s），请改为唯一值'
                          % (m, len(ws), '、'.join(str(x.get('name') or x.get('type')) for x in ws)))
    for (sm, m), n in sub_counts.items():
        if n > 1:
            warnings.append('子表 %s 内列 model「%s」重复 %d 次' % (sm, m, n))

    config = design.get('config') or {}
    title = config.get('titleField')
    found = None
    if title:
        for w, _p, _s in iter_widgets(items):
            if w.get('model') == title:
                found = w
                break
    if found is None:
        cand = None
        for w, _p, _s in iter_widgets(items):
            if _can_be_title(w):
                cand = w
                break
        if cand is None:
            errors.append('没有支持设为标题的字段：请添加一个可作为标题的字段（%s 等）'
                          % ', '.join(TITLE_FIELD_TYPES[:6]))
        elif title:
            warnings.append('config.titleField「%s」对应的控件不存在；设计器会自动改成 %s，脚本保存不会自动修正'
                            % (title, _wname(cand)))
        else:
            warnings.append('config.titleField 为空；设计器会自动设为 %s，脚本保存不会自动设置' % _wname(cand))
    elif not _can_be_title(found):
        warnings.append('config.titleField 指向 %s [%s]，该类型不支持设为标题' % (_wname(found), found.get('type')))
    return errors, warnings


# ============================================================
# JS 语法检查
# ============================================================

# 已检查过的代码（sha1 → 结果），避免同一段代码反复起 node 进程
_JS_CHECK_CACHE = {}


def check_js_syntax(code):
    """用 node --check 检查 JS 增强代码语法。

    代码与运行态一样被包进普通函数体（顶层可 return、不能顶层 await）。

    Returns:
        None：语法正确、代码为空，或本机无 node（跳过）
        str： 语法错误信息（行号已换算回原代码）
    """
    if not isinstance(code, str) or not code.strip():
        return None
    node = shutil.which('node')
    if not node:
        return None
    digest = hashlib.sha1(code.encode('utf-8')).hexdigest()
    if digest in _JS_CHECK_CACHE:
        return _JS_CHECK_CACHE[digest]
    # 与运行态相同的包裹方式：function (event, data, api, on, moment, vm) { 代码 }
    wrapped = 'function __jx(event, data, api, on, moment, vm){\n' + code + '\n}\n'
    fd, path = tempfile.mkstemp(suffix='.js', prefix='jx_check_')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(wrapped)
        try:
            proc = subprocess.run([node, '--check', path], capture_output=True,
                                  text=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode == 0:
            result = None
        else:
            result = _format_node_error(proc.stderr or proc.stdout, path,
                                        code_lines=len(code.splitlines()))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    _JS_CHECK_CACHE[digest] = result
    return result


def _format_node_error(text, path, code_lines=None):
    """整理 node --check 的输出：去掉临时文件路径，行号减去包裹行。

    node 输出形如（macOS 下路径可能被解析成 /private/var/...）：
        /tmp/
        foo(
           ^
        SyntaxError: missing ) after argument list
    """
    lines = (text or '').splitlines()
    loc_re = re.compile(r'^(.*jx_check_[^/\\]*\.js):(\d+)')
    line_no, snippet, msg = None, '', ''
    for idx, ln in enumerate(lines):
        mt = loc_re.match(ln)
        if mt and line_no is None:
            # 减去包裹函数头那一行
            line_no = int(mt.group(2)) - 1
            if idx + 1 < len(lines):
                snippet = lines[idx + 1].strip()
            continue
        if not msg and re.match(r'^\s*\w*Error\b', ln):
            msg = ln.strip()
    parts = [msg or 'SyntaxError']
    if line_no is not None and code_lines is not None and line_no > code_lines:
        # 报错落在包裹函数的闭合括号上：通常是代码里括号/引号没闭合
        parts.append('代码末尾（检查括号、引号是否闭合）')
        snippet = ''
    elif line_no is not None:
        parts.append('第 %d 行' % max(line_no, 1))
    if snippet:
        parts.append('附近：%s' % snippet[:120])
    return '，'.join(parts)


def validate_js(design):
    """检查 config.expand.js 与按钮控件 event.click 的语法。

    Returns:
        (errors, warnings)；无 node 时返回 ([], [提示])
    """
    design = _as_design(design)
    errors, warnings = [], []
    targets = []
    expand = (design.get('config') or {}).get('expand') or {}
    if isinstance(expand, dict) and isinstance(expand.get('js'), str) and expand['js'].strip():
        targets.append(('JS增强 config.expand.js', expand['js']))
    for w, _p, _s in iter_widgets(design.get('list')):
        ev = w.get('event')
        if isinstance(ev, dict) and isinstance(ev.get('click'), str) and ev['click'].strip():
            targets.append(('按钮 %s 点击事件 event.click' % _wname(w), ev['click']))
    if not targets:
        return errors, warnings
    if not shutil.which('node'):
        warnings.append('本机没有 node，跳过 JS 增强语法检查')
        return errors, warnings
    for where, code in targets:
        err = check_js_syntax(code)
        if err:
            errors.append('%s 语法错误：%s' % (where, err))
    return errors, warnings


# ============================================================
# 汇总入口
# ============================================================

def validate_design(design, check_js=True):
    """整单保存前的汇总校验。

    Args:
        design:   设计 JSON（dict 或字符串）
        check_js: 是否检查 JS 语法（需要本机 node，无则跳过）

    Returns:
        (errors, warnings) 两个字符串列表
    """
    design = _as_design(design)
    errors, warnings = [], []
    checks = [
        validate_design_basic(design),
        validate_form_config(design.get('config') or {}),
        validate_biz_rules(design),
    ]
    if check_js:
        checks.append(validate_js(design))
    for e, w in checks:
        errors.extend(e)
        warnings.extend(w)
    return errors, warnings


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('用法: python3 design_validators.py <design.json>')
        sys.exit(2)
    with open(sys.argv[1], 'r', encoding='utf-8') as fh:
        _d = json.load(fh)
    _e, _w = validate_design(_d)
    for _x in _e:
        print('[错误] ' + _x)
    for _x in _w:
        print('[警告] ' + _x)
    print('错误 %d 条，警告 %d 条' % (len(_e), len(_w)))
    sys.exit(1 if _e else 0)
