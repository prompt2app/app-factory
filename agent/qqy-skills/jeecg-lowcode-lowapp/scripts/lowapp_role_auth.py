#!/usr/bin/env python3
"""敲敲云应用「用户 → 角色权限」管理（/online/lowAppAuth/*）。

只从命令行读连接信息，只从 JSON 读业务参数；禁止在本文件写死 api-base / token / 租户 / 应用。
所有名称（角色名、工作表名、视图名、字段名、按钮名、用户/部门/系统角色/职位名、权限中文）
都在运行时按当前租户、当前应用现查解析，查不到就报错列出候选，不猜。

用法:
  python lowapp_role_auth.py --api-base <URL> --token <TOKEN> --tenant-id <TID> --app-id <APPID> --json '{"action":"list"}'
  python lowapp_role_auth.py ... --config <utf8.json>

action 见 references/lowapp-role-auth.md。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import urllib.error

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from desform_lowapp_utils import init_lowapp  # noqa: E402
from desform_utils import api_request  # noqa: E402

P = '/online/lowAppAuth'
APP_ID = None

# 字典取不到时的兜底（与前端字典 easyAuthRecord / easyAuthOperation / superAuthOptTable / superAuthOptRecord 同值）
_FALLBACK_DICTS = {
    'easyAuthRecord': [
        ('read_all_update_all', '可查看、编辑、删除所有记录'),
        ('read_all_update_myself', '可查看所有记录，但只能编辑、删除自己拥有的记录'),
        ('read_join_update_myself', '可查看加入的，只能编辑、删除自己拥有的记录'),
        ('readonly', '对所有记录只有查看权限'),
    ],
    'easyAuthOperation': [('add', '新增'), ('share', '分享'), ('import', '导入'), ('export', '导出'),
                          ('comment', '讨论'), ('print', '系统打印'), ('download', '附件下载'), ('log', '日志')],
    'superAuthOptTable': [('share_table', '分享'), ('import_table', '导入'), ('export_table', '导出'),
                          ('comment_table', '讨论'), ('log_table', '日志'), ('batch_table', '批量操作')],
    'superAuthOptRecord': [('share_record', '分享'), ('comment_record', '讨论'), ('print_record', '系统打印'),
                           ('download_record', '附件下载'), ('log_record', '日志')],
}
# 高级模式表级操作里前端暂时屏蔽的项（UI 不显示，不提交）
_HIDDEN_TABLE_OPS = {'share_table', 'comment_table', 'log_table'}
# 高级模式记录范围：查看 all/join，编辑/删除 all/own
_SCOPE_WORDS = {'全部': 'all', '所有': 'all', '用户拥有的': 'own', '拥有的': 'own', '自己': 'own',
                '用户加入的': 'join', '加入的': 'join'}
_SCOPE_ALLOWED = {'read': {'all', 'join'}, 'update': {'all', 'own'}, 'delete': {'all', 'own'}}
_MEMBER_TYPES = {'users': 'sys_user', 'departs': 'sys_depart', 'roles': 'sys_role', 'positions': 'sys_position'}


# ---------------------------------------------------------------- 基础

def call(path, data=None, method='GET', params=None):
    try:
        r = api_request(path, data=data, method=method, params=params)
    except urllib.error.HTTPError as e:  # 带出后端原因（如「Token失效，请重新登录!」）
        try:
            msg = json.loads(e.read().decode('utf-8')).get('message')
        except Exception:
            msg = None
        raise RuntimeError(f'{method} {path} HTTP {e.code}: {msg or e.reason}') from None
    if not r.get('success'):
        raise RuntimeError(f'{method} {path} 失败: {r.get("message")}')
    return r.get('result')


def _dict(code):
    try:
        items = call(f'/sys/dict/getDictItems/{code}')
        if items:
            return [(i['value'], i.get('text') or i.get('label')) for i in items]
    except Exception:
        pass
    return _FALLBACK_DICTS[code]


def _pick(word, options, what):
    """options: [(value, text)]；word 可写 value 或中文 text。"""
    for v, t in options:
        if word == v or word == t:
            return v
    raise ValueError(f'{what}「{word}」不存在，可选: {[t for _, t in options]}')


def _unique(cands, word, what, label):
    if len(cands) == 1:
        return cands[0]
    if not cands:
        raise ValueError(f'{what}「{word}」未找到')
    raise ValueError(f'{what}「{word}」匹配到多条，请改用 id: {[label(c) for c in cands]}')


def roles():
    return call(f'{P}/roleList', params={'appId': APP_ID, 'column': 'orderNum', 'order': 'asc', 'countFlag': '1'}) or []


def find_role(word):
    word = str(word)
    rs = roles()
    c = [r for r in rs if r['id'] == word] or [r for r in rs if r['name'] == word]
    if not c:
        raise ValueError(f'角色「{word}」未找到，现有: {[r["name"] for r in rs]}')
    return _unique(c, word, '角色', lambda r: (r['name'], r['id']))


def role_info(rid):
    return call(f'{P}/authRoleInfo', params={'id': rid})


def forms_and_views():
    d = call('/desform/queryFormAndView', params={'appId': APP_ID}) or {}
    forms = []
    for f in d.get('formList') or []:
        code = f.get('compatibleCode') if f.get('type') == 'form' else f.get('id')
        forms.append({'code': code, 'title': f.get('title'), 'type': f.get('type')})
    return forms, d.get('viewList') or []


def find_form(word, forms):
    c = [f for f in forms if word in (f['code'], f['title'])]
    if not c:
        raise ValueError(f'应用项「{word}」不在本应用，现有: {[f["title"] for f in forms]}')
    return _unique(c, word, '应用项', lambda f: (f['title'], f['code']))


def _b(v):
    return 1 if v in (1, True, '1', 'Y', 'y', '是', '✓') else 0


# ---------------------------------------------------------------- 简单模式

def build_easy(spec, base=None):
    """base: 现有 role_info（update 时保留未指定项）。"""
    scope = spec.get('scope')
    sub = spec.get('subordinate')
    ops = spec.get('ops')
    old_rec = ((base or {}).get('recordAuthList') or [{}])[0] if base and base.get('authMode') == 'easy' else {}
    old_ops = [o['opKey'] for o in (base or {}).get('operationAuthList') or [] if o.get('opStatus') == 1] \
        if base and base.get('authMode') == 'easy' else None
    scope_key = _pick(scope, _dict('easyAuthRecord'), '权限') if scope else old_rec.get('scopeKey') or 'read_all_update_myself'
    op_opts = _dict('easyAuthOperation')
    if ops is None:
        keys = old_ops if old_ops is not None else [v for v, _ in op_opts]
    elif ops in ('all', '全部'):
        keys = [v for v, _ in op_opts]
    else:
        keys = [_pick(o, op_opts, '操作权限') for o in ops]
    if scope_key == 'readonly':  # 前端：只读范围自动去掉「新增」
        keys = [k for k in keys if k != 'add']
    return {
        'recordAuthList': [{'scopeKey': scope_key,
                            'subordinate': _b(sub) if sub is not None else int(old_rec.get('subordinate') or 0)}],
        'operationAuthList': [{'opKey': k, 'opType': 'easy', 'opStatus': 1} for k in keys],
    }


# ---------------------------------------------------------------- 高级模式

def _strip(rows, keys):
    return [{k: r.get(k) for k in keys} for r in rows or []]


def build_super(spec_forms, base=None):
    """spec_forms: [{form, create, read, update, delete, views, record, ops, fields}]。
    未在 spec 中出现的应用项：update 时保留现状，create 时全部关闭（与 UI 切到高级模式后的初始态一致）。"""
    forms, views = forms_and_views()
    is_super = base and base.get('authMode') not in (None, 'easy')
    old_fa = base.get('formAuthList') or [] if is_super else []
    old_rec = _strip(base.get('recordAuthList'), ('designFormCode', 'scopeKey', 'subordinate', 'scopeType')) if is_super else []
    old_ops = _strip(base.get('operationAuthList'), ('designFormCode', 'opKey', 'opType', 'opStatus')) if is_super else []
    old_fld = _strip(base.get('fieldAuthList'), ('designFormCode', 'fieldKey', 'authCreate', 'authUpdate', 'authRead')) if is_super else []

    specs = {}
    for s in spec_forms or []:
        f = find_form(s['form'], forms)
        specs[f['code']] = (f, s)

    def old_row(code, view_id=None, auth_type=None):
        for r in old_fa:
            if r.get('designFormCode') == code and (r.get('viewId') or None) == view_id \
                    and (auth_type is None or r.get('authType') == auth_type):
                return r
        return {}

    form_auth, rec, ops, fld = [], [], [], []
    for f in forms:
        code, typ = f['code'], f['type']
        f_views = [v for v in views if v.get('designFormCode') == code]
        spec = specs.get(code, (None, None))[1]
        if typ not in ('form', 'desform'):  # drag 仪表盘等：只有查看
            if spec is not None and 'read' in spec:
                read = _b(spec['read'])
            else:
                read = int(old_row(code, auth_type=typ).get('authRead') or 0)
            form_auth.append({'designFormCode': code, 'authType': typ, 'authRead': read})
            continue
        if spec is None:
            fr = old_row(code, auth_type=typ)
            create = int(fr.get('authCreate') or 0)
            vrows = []
            for v in f_views:
                o = old_row(code, v['id'], 'view')
                vrows.append((v, int(o.get('authRead') or 0), int(o.get('authUpdate') or 0), int(o.get('authDelete') or 0)))
        else:
            # 没写的表级开关沿用现状（create 时现状为空 = 0）；只改 fields/ops/record 时不会把表级权限清掉
            fr = old_row(code, auth_type=typ)
            create = _b(spec['create']) if 'create' in spec else int(fr.get('authCreate') or 0)
            vspec = spec.get('views')

            def dflt(o):
                return tuple(_b(spec[k]) if k in spec else int(o.get('auth' + k.capitalize()) or 0)
                             for k in ('read', 'update', 'delete'))
            if vspec:
                vnames = {v['title']: v for v in f_views} | {v['id']: v for v in f_views}
                for k in vspec:
                    if k not in vnames:
                        raise ValueError(f'「{f["title"]}」没有视图「{k}」，现有: {[v["title"] for v in f_views]}')
            vrows = []
            for v in f_views:
                vs = (vspec or {}).get(v['title'], (vspec or {}).get(v['id']))
                if vs is None:
                    r_, u_, d_ = (0, 0, 0) if vspec else dflt(old_row(code, v['id'], 'view'))
                else:
                    r_, u_, d_ = _b(vs.get('read', 0)), _b(vs.get('update', 0)), _b(vs.get('delete', 0))
                if u_ or d_:  # 前端：勾编辑会联动勾查看
                    r_ = 1
                vrows.append((v, r_, u_, d_))
        f_read = int(any(r for _, r, _, _ in vrows))
        f_upd = int(any(u for _, _, u, _ in vrows))
        f_del = int(any(d for _, _, _, d in vrows))
        if not f_views and spec is not None:  # 无视图的表：直接取表级
            f_read, f_upd, f_del = dflt(fr)
        for v, r_, u_, d_ in vrows:
            form_auth.append({'designFormCode': code, 'viewId': v['id'], 'authType': 'view', 'authCreate': create,
                              'authUpdate': u_, 'authDelete': d_, 'authRead': r_})
        form_auth.append({'designFormCode': code, 'authType': typ, 'authCreate': create,
                          'authUpdate': f_upd, 'authDelete': f_del, 'authRead': f_read})
        enabled = {'read': f_read, 'update': f_upd, 'delete': f_del, 'create': create}

        # 记录范围
        if spec is not None and 'record' in spec:
            rs = spec['record'] or {}
            sub = _b(rs.get('subordinate', 0))
            for st in ('read', 'update', 'delete'):
                val = rs.get(st)
                if not val or not enabled[st]:
                    continue
                key = _SCOPE_WORDS.get(val, val)
                if key not in _SCOPE_ALLOWED[st]:
                    raise ValueError(f'「{f["title"]}」记录范围 {st}={val} 非法，可选: {sorted(_SCOPE_ALLOWED[st])}')
                rec.append({'designFormCode': code, 'scopeType': st, 'scopeKey': key, 'subordinate': sub})
        else:
            rec += [r for r in old_rec if r['designFormCode'] == code and enabled.get(r.get('scopeType'))]

        # 操作权限
        if spec is not None and 'ops' in spec:
            os_ = spec['ops'] or {}
            groups = [('table', [o for o in _dict('superAuthOptTable') if o[0] not in _HIDDEN_TABLE_OPS]),
                      ('record', _dict('superAuthOptRecord')),
                      ('button', [(b['id'], b.get('label')) for b in
                                  call('/desform/button/list', params={'designFormCode': code}) or []])]
            for typ_, opts in groups:
                want = os_.get(typ_)
                on = {v for v, _ in opts} if want in (None, 'all', '全部') else {_pick(w, opts, f'{typ_} 操作') for w in want}
                ops += [{'designFormCode': code, 'opKey': v, 'opType': typ_, 'opStatus': int(v in on)} for v, _ in opts]
        else:
            ops += [o for o in old_ops if o['designFormCode'] == code]

        # 字段权限
        if spec is not None and 'fields' in spec:
            fs = spec['fields'] or {}
            all_f = (call(f'/desform/api/fields/{code}', params={'subTable': 'true'}) or {}).get('fields') or []
            names = {x['name'] for x in all_f} | {x['key'] for x in all_f}
            for k in fs:
                if k not in names:
                    raise ValueError(f'「{f["title"]}」没有字段「{k}」')
            # 未列出的字段 / 列出但没写的列：有现状沿用现状，没有（新建、或之前没配过）才默认开
            old_f = {x['fieldKey']: x for x in old_fld if x['designFormCode'] == code}
            for x in all_f:
                s = fs.get(x['name'], fs.get(x['key'])) or {}
                o = old_f.get(x['key'])
                vals = {k: (enabled[k] and (_b(s[k]) if k in s else
                                            (int(o.get('auth' + k.capitalize()) or 0) if o else 1)))
                        for k in ('create', 'read', 'update')}
                fld.append({'designFormCode': code, 'fieldKey': x['key'], 'authCreate': int(vals['create']),
                            'authUpdate': int(vals['update']), 'authRead': int(vals['read'])})
        else:
            fld += [x for x in old_fld if x['designFormCode'] == code]

    return {'formAuthList': form_auth, 'recordAuthList': rec, 'operationAuthList': ops, 'fieldAuthList': fld}


# ---------------------------------------------------------------- 角色读写

def payload(cfg, base=None):
    mode = cfg.get('mode') or (base or {}).get('authMode') or 'easy'
    if mode in ('简单', 'simple'):
        mode = 'easy'
    if mode in ('高级', 'advanced'):
        mode = 'super'
    data = {
        'name': cfg.get('name') or (base or {}).get('name'),
        'description': cfg['description'] if 'description' in cfg else (base or {}).get('description'),
        'authMode': mode,
        'appId': APP_ID,
        'orderNum': cfg.get('orderNum', (base or {}).get('orderNum')),
    }
    if not data['name']:
        raise ValueError('JSON 必须提供 name')
    if mode == 'easy':
        data.update(build_easy(cfg, base))
    else:
        data.update(build_super(cfg.get('forms'), base))
    return data


def summarize(info):
    out = {k: info.get(k) for k in ('id', 'name', 'code', 'authMode', 'description')}
    if info.get('code') == 'admin':
        out['note'] = '管理员角色拥有应用全部权限，不可配置'
        return out
    if info.get('authMode') == 'easy':
        rec = (info.get('recordAuthList') or [{}])[0]
        out['scope'] = dict(_dict('easyAuthRecord')).get(rec.get('scopeKey'), rec.get('scopeKey'))
        out['subordinate'] = rec.get('subordinate')
        ops = dict(_dict('easyAuthOperation'))
        out['ops'] = [ops.get(o['opKey'], o['opKey']) for o in info.get('operationAuthList') or [] if o.get('opStatus') == 1]
        return out
    forms, views = forms_and_views()
    vt = {v['id']: v.get('title') for v in views}
    fa = info.get('formAuthList') or []
    rows = []
    for f in forms:
        main = next((r for r in fa if r.get('designFormCode') == f['code'] and r.get('authType') == f['type']), {})
        vs = [r for r in fa if r.get('designFormCode') == f['code'] and r.get('authType') == 'view']
        item = {'form': f['title'], 'type': f['type'], 'read': main.get('authRead') or 0}
        if f['type'] in ('form', 'desform'):
            item.update(create=main.get('authCreate') or 0, update=main.get('authUpdate') or 0,
                        delete=main.get('authDelete') or 0)
            on = {vt.get(r['viewId'], r['viewId']): {'read': r['authRead'], 'update': r['authUpdate'],
                                                     'delete': r['authDelete']}
                  for r in vs if r.get('authRead') or r.get('authUpdate') or r.get('authDelete')}
            if on:
                item['views'] = on
            rec = {r['scopeType']: r['scopeKey'] for r in info.get('recordAuthList') or [] if r.get('designFormCode') == f['code']}
            if rec:
                item['record'] = rec
            ops = [o for o in info.get('operationAuthList') or [] if o.get('designFormCode') == f['code']]
            if ops:
                item['ops_on'] = [o['opKey'] for o in ops if o.get('opStatus') == 1]
            n = sum(1 for x in info.get('fieldAuthList') or [] if x.get('designFormCode') == f['code'])
            if n:
                item['fieldAuthCount'] = n
        if any(item.get(k) for k in ('read', 'create', 'update', 'delete')):
            rows.append(item)
    out['granted'] = rows
    out['grantedCount'] = f'{len(rows)}/{len(forms)}'
    return out


# ---------------------------------------------------------------- 成员

def members(role_id=None):
    params = {'appId': APP_ID, 'pageNo': 1, 'pageSize': 1000}
    if role_id:
        params['authRoleId'] = role_id
    return (call(f'{P}/authRoleUserList', params=params) or {}).get('records') or []


def _flat_departs(nodes, out):
    for n in nodes or []:
        out.append(n)
        _flat_departs(n.get('children'), out)
    return out


def resolve_targets(typ, words):
    if typ == 'sys_user':
        ids = []
        for w in words:
            recs = []
            for k in ('username', 'realname'):
                recs = (call('/sys/user/selectUserList', params={k: w, 'pageSize': 50}) or {}).get('records') or []
                recs = [u for u in recs if u.get(k) == w]
                if recs:
                    break
            u = _unique(recs, w, '用户', lambda u: (u.get('username'), u.get('realname')))
            ids.append(u['id'])
        return ids
    if typ == 'sys_depart':
        pool = _flat_departs(call('/sys/sysDepart/queryTreeList'), [])
        return [_unique([d for d in pool if w in (d.get('id'), d.get('departName'))], w, '部门',
                        lambda d: (d.get('departName'), d.get('id')))['id'] for w in words]
    if typ == 'sys_role':
        pool = (call('/sys/role/listByTenant', params={'pageSize': 1000}) or {}).get('records') or []
        return [_unique([r for r in pool if w in (r.get('id'), r.get('roleName'), r.get('roleCode'))], w, '系统角色',
                        lambda r: (r.get('roleName'), r.get('roleCode')))['id'] for w in words]
    pool = (call('/sys/position/list', params={'pageSize': 1000}) or {}).get('records') or []
    return [_unique([p for p in pool if w in (p.get('id'), p.get('name'), p.get('code'))], w, '职位',
                    lambda p: (p.get('name'), p.get('code')))['id'] for w in words]


def match_members(cfg, pool):
    """按 users/departs/roles/positions 名称在已有成员里找 relationId。"""
    hit = []
    for k, typ in _MEMBER_TYPES.items():
        for w in cfg.get(k) or []:
            c = [m for m in pool if m['type'] == typ and w in (m.get('relationId'), m.get('relationName'))]
            if not c:
                ids = resolve_targets(typ, [w])
                c = [m for m in pool if m['type'] == typ and m.get('relationId') in ids]
            if not c:
                raise ValueError(f'成员「{w}」不在该范围内')
            hit += c
    if not hit:
        raise ValueError('至少给出 users / departs / roles / positions 之一')
    return hit


# ---------------------------------------------------------------- 入口

def run(cfg):
    a = cfg.get('action')
    if a == 'list':
        return [{k: r.get(k) for k in ('id', 'name', 'code', 'authMode', 'count', 'orderNum', 'description')} for r in roles()]
    if a == 'get':
        info = role_info(find_role(cfg['role'])['id'])
        return info if cfg.get('raw') else summarize(info)
    if a == 'create':
        if cfg.get('orderNum') is None:
            cfg['orderNum'] = max([r.get('orderNum') or 0 for r in roles()] or [0]) + 1
        data = payload(cfg)
        if cfg.get('dryRun'):
            return data
        rid = call(f'{P}/authRoleInfo', data=data, method='POST')
        return summarize(role_info(rid if isinstance(rid, str) else find_role(data['name'])['id']))
    if a == 'update':
        r = find_role(cfg['role'])
        if r.get('code') == 'admin':
            raise ValueError('管理员角色不可配置')
        base = role_info(r['id'])
        if base.get('orderNum') is None:  # authRoleInfo 不回 orderNum，取 roleList 的，避免保存后排序丢失
            base['orderNum'] = r.get('orderNum')
        data = payload(cfg, base)
        data['id'] = r['id']
        if cfg.get('dryRun'):
            return data
        call(f'{P}/authRoleInfo', data=data, method='PUT')
        return summarize(role_info(r['id']))
    if a == 'delete':
        r = find_role(cfg['role'])
        if r.get('code') == 'admin':
            raise ValueError('管理员角色不可删除')
        api_request(f'{P}/authRoleInfo?id={r["id"]}', method='DELETE')
        left = roles()
        if r['id'] in [x['id'] for x in left]:
            raise RuntimeError('删除后回读仍存在')
        return {'deleted': r['name'], 'remaining': [x['name'] for x in left]}
    if a == 'copy':
        r = find_role(cfg['role'])
        name = cfg.get('name') or r['name'] + '-复制'
        call(f'{P}/copyAuthRole', data={'id': r['id'], 'name': name}, method='POST')
        return summarize(role_info(find_role(name)['id']))
    if a == 'members':
        rid = find_role(cfg['role'])['id'] if cfg.get('role') else None
        rn = {r['id']: r['name'] for r in roles()}
        return [{'role': rn.get(m['authRoleId'], m['authRoleId']), 'type': m['type'], 'name': m.get('relationName'),
                 'relationId': m.get('relationId'), 'owner': bool(m.get('isOwner'))} for m in members(rid)]
    if a == 'add_members':
        r = find_role(cfg['role'])
        if r.get('code') == 'admin' and not cfg.get('confirmAdmin'):
            raise ValueError('加入管理员角色 = 授予应用全部权限，确需如此请加 "confirmAdmin": true')
        done = []
        for k, typ in _MEMBER_TYPES.items():
            if cfg.get(k):
                ids = resolve_targets(typ, cfg[k])
                call(f'{P}/authRoleUser', data={'appId': APP_ID, 'authRoleId': r['id'],
                                                'relationIdList': ids, 'type': typ}, method='POST')
                done.append({typ: cfg[k]})
        return {'role': r['name'], 'added': done, 'members': run({'action': 'members', 'role': r['id']})}
    if a == 'remove_members':
        rid = find_role(cfg['role'])['id'] if cfg.get('role') else None
        hit = match_members(cfg, members(rid))
        if any(m.get('isOwner') for m in hit):
            raise ValueError('不能移出应用所有者')
        body = {'appId': APP_ID, 'relationIdList': sorted({m['relationId'] for m in hit})}
        if rid:
            body['authRoleId'] = rid
        call(f'{P}/authRoleUser', data=body, method='DELETE')
        return {'removed': [m['relationName'] for m in hit], 'scope': '该角色' if rid else '整个应用'}
    if a == 'set_member_roles':
        hit = match_members(cfg, members(None))
        targets = [find_role(x)['id'] for x in cfg['toRoles']]
        by_role = {}
        for m in hit:
            by_role.setdefault(m['authRoleId'], {})[m['relationId']] = m['type']
        for old, rel in by_role.items():
            call(f'{P}/authRoleUser', data={'appId': APP_ID, 'authRoleId': old, 'authRoleIdList': targets,
                                            'relationUserList': [{'id': i, 'type': t} for i, t in rel.items()]},
                 method='PUT')
        return run({'action': 'members'})
    raise ValueError(f'未知 action: {a}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api-base', required=True)
    ap.add_argument('--token', required=True)
    ap.add_argument('--tenant-id', required=True)
    ap.add_argument('--app-id', required=True)
    ap.add_argument('--json')
    ap.add_argument('--config')
    a = ap.parse_args()
    if a.json:
        cfg = json.loads(a.json)
    elif a.config:
        raw = open(a.config, 'rb').read()
        cfg = None
        for enc in ('utf-8-sig', 'gbk'):
            try:
                cfg = json.loads(raw.decode(enc))
                break
            except Exception:
                pass
        if cfg is None:
            raise SystemExit('无法解析 --config')
    else:
        raise SystemExit('必须提供 --json 或 --config')
    global APP_ID
    APP_ID = str(a.app_id)
    init_lowapp(a.api_base, a.token, tenant_id=a.tenant_id, app_id=APP_ID, prewarm=False)
    try:
        res = run(copy.deepcopy(cfg))
        print(json.dumps({'success': True, 'action': cfg.get('action'), 'result': res}, ensure_ascii=False, indent=2))
    except Exception as e:
        print(json.dumps({'success': False, 'action': cfg.get('action'), 'message': str(e)}, ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == '__main__':
    main()
