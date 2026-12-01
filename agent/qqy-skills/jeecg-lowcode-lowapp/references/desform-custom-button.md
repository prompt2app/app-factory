# 自定义动作参考文档

自定义动作包含两类功能：
- **自定义按钮**：列表视图中的操作按钮，通过独立的 `/desform/button/*` API 管理
- **自定义规则**：目前只有**删除规则**，控制用户是否可以删除记录，通过 `PUT /desform/view/updateViewConfig` 配置

> ⚠️ **执行入口是 CLI 一条命令** `scripts/list_view/desform_custom_button.py`（建/改/删/查/视图绑定/排序，支持字段中文名解析、rule 合法化、link-record 目标表自动推断；JSON 约定见 SKILL.md「自定义动作」章节）。本文档只作**数据结构与规则参考**，下方 Python 工具函数仅供脚本内部/特殊场景使用——业务操作不要手写调用它的临时 .py。

---

## 删除规则（customRules.delete）

删除规则配置在**视图级别**，通过更新视图配置接口写入。

### 数据结构

```json
{
    "id": "<视图ID>",
    "customRules": {
        "delete": {
            "enabled": true,
            "conditionType": "and",
            "conditionsGroup": [
                {
                    "matchType": "and",
                    "showPop": false,
                    "queryItems": [
                        {
                            "field": "select_1775716186796_352048",
                            "rule": "eq",
                            "type": "select",
                            "val": "已完成",
                            "valText": ""
                        }
                    ]
                }
            ],
            "allowDelete": "Y",
            "tipMessage": ""
        }
    }
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否启用删除规则，默认 `false`（不启用时所有人均可删除） |
| `conditionType` | `"and"` \| `"or"` | 条件分组之间的关系 |
| `conditionsGroup` | array | 条件分组，格式与自定义按钮的 `conditionsGroup` 完全一致 |
| `allowDelete` | `"Y"` \| `"N"` | 满足条件时的行为：`"Y"` = 允许删除（白名单模式），`"N"` = 禁止删除（黑名单模式） |
| `tipMessage` | string | 不允许删除时的提示信息，默认为空 |

> `conditionsGroup` 中的 `rule` 值规则与自定义按钮显示条件完全一致，参见 `references/desform-filter-rules.md`。

### API 调用

```
PUT /desform/view/updateViewConfig
Content-Type: application/json

{
    "id": "<视图ID>",
    "customRules": { ... }
}
```

### Python 示例

```python
import sys, requests
sys.path.insert(0, r'<skill目录>/scripts')
from desform_utils import init_api, query_list_views

init_api('<api_base>', '<token>')

# 获取视图 ID
views = query_list_views('my_form_code')
view_id = next(v['id'] for v in views if v['name'] == '全部')

# 设置删除规则：任务状态为"已完成"时才允许删除
import requests
resp = requests.put(
    '<api_base>/desform/view/updateViewConfig',
    headers={'X-Access-Token': '<token>', 'Content-Type': 'application/json'},
    json={
        "id": view_id,
        "customRules": {
            "delete": {
                "enabled": True,
                "conditionType": "and",
                "conditionsGroup": [
                    {
                        "matchType": "and",
                        "showPop": False,
                        "queryItems": [
                            {
                                "field": "select_xxx",
                                "rule": "eq",
                                "type": "select",
                                "val": "已完成",
                                "valText": ""
                            }
                        ]
                    }
                ],
                "allowDelete": "Y",
                "tipMessage": "只有状态为已完成的记录才能删除"
            }
        }
    }
)
print(resp.json())
```

### 禁用删除规则

```python
resp = requests.put(
    '<api_base>/desform/view/updateViewConfig',
    headers={'X-Access-Token': '<token>', 'Content-Type': 'application/json'},
    json={"id": view_id, "customRules": {"delete": {"enabled": False}}}
)
```

---

## 自定义按钮

自定义按钮是列表视图中的操作扩展功能，通过独立的 `/desform/button/*` API 管理，与视图配置完全分离。

---

## 数据结构（ButtonInfo）

```typescript
interface ButtonInfo {
  id?: string;              // 按钮唯一ID（新建时不传，由后端生成）
  label: string;            // 按钮名称（显示文本）
  icon: string;             // Iconify 图标名，格式：{集合}:{图标名}，如 "ant-design:check-circle-outlined"
  color: string;            // 按钮颜色（RGB格式，见下方预设色）
  note: string;             // 按钮说明/tooltip 文字
  showStatus: string;       // 显示方式：'always' | 'condition'
  clickThen: string;        // 点击动作：'execute' | 'confirm' | 'form'
  flowStatus: boolean;      // 是否关联工作流（form 模式下可选，其他模式见说明）
  processId?: string;       // 工作流流程ID（后端保存时自动生成，不需手动传入）
  seq?: number;             // 排序序号
  allView?: boolean;        // true=全局按钮（出现在所有视图），false/不传=仅当前视图

  // showStatus='condition' 时配置（推荐使用新格式 conditionsGroup）
  conditionsGroup?: FilterItemGroup[];
  conditionType?: 'and' | 'or';   // 条件分组之间的关系
  conditionList?: FilterItem[];    // 旧格式（兼容），单分组条件

  // clickThen='confirm' 时配置
  confirmText?: {
    tip: string;    // 提示文字
    ok: string;     // 确认按钮文字
    cancel: string; // 取消按钮文字
  };

  // clickThen='form' 时配置
  buttonFormConfig?: {
    formTable: string;         // 'current'=当前表，'link-record'=关联记录表
    formType: string;          // 'update'=编辑字段，'create'=新建记录
    updateFieldList?: FormField[];  // formType='update' 时，指定可编辑字段
    createFormCode?: string;   // formType='create' 时，目标表单编码
    createFormField?: string;  // formType='create' 时，与当前记录关联的字段
    linkRecordField?: string;  // formTable='link-record' 时，关联记录字段 model
    linkRecordTable?: string;  // formTable='link-record' 时，关联表单编码
  };
}

interface FormField {
  // ⚠️ key 必须是列的原始 key（无类型前缀），不是 model！
  // 例如：key="1775716186796_271142"，而不是 model="select_1775716186796_352048"
  // 通过 get_form_fields(code) 返回的 fields_map[字段名]['key'] 获取
  key: string;         // 列 key（无类型前缀，如 "1775716186796_271142"）
  attr: string;        // '' | 'readonly' | 'required'
  defaultVal: string;  // 默认值
}

interface FilterItemGroup {
  matchType: 'and' | 'or';  // 组内条件的关系
  queryItems: FilterItem[];
}

interface FilterItem {
  field: string;                        // 字段 model
  rule: string;                         // 运算符
  val: string | number | any[];         // 条件值
  type?: string;                        // 字段类型
  name?: string;                        // 字段名（展示用）
  valText?: string;                     // 条件值文本（展示用）
}
```

---

## clickThen 三种动作模式

### `execute` — 直接执行工作流

点击后立即触发工作流，无任何弹窗。

- `flowStatus` 必须为 `true`，且必须已关联工作流（processId 有效）
- 适合：一键提交、一键标记等不需要额外输入的操作
- 关联工作流：见下方"工作流关联说明"

### `confirm` — 二次确认后执行工作流

点击后弹出确认对话框，用户确认后触发工作流。

- `flowStatus` 必须为 `true`，且必须已关联工作流
- 必须配置 `confirmText`
- 适合：删除、归档、发送通知等需要防止误操作的场景

```python
button = {
  "clickThen": "confirm",
  "flowStatus": True,
  "confirmText": {
    "tip": "确定要发送通知吗？",
    "ok": "确定",
    "cancel": "取消"
  }
}
```

### `form` — 打开表单操作

点击后弹出表单弹窗，用户填写后保存，可选是否同时触发工作流。

- `flowStatus` 可为 `true` 或 `false`（若为 `false` 则无需关联工作流，**完全可以纯 API 完成**）
- 必须配置 `buttonFormConfig`

**表单操作子类型（formTable × formType 组合）：**

| formTable | formType | 效果 |
|-----------|----------|------|
| `current` | `update` | 编辑当前记录的指定字段（弹窗只展示 updateFieldList 中的字段） |
| `current` | `create` | 在当前表单中新建一条记录 |
| `link-record` | `update` | 编辑当前记录关联的关联记录表字段 |
| `link-record` | `create` | 在关联记录表中新建一条关联记录 |

**新建关联记录（源码核对 2026-09-15 `ButtonFormConfig.vue`/`useCustomButton.ts`）：** `formTable`=「填写对象」`current`当前记录/`link-record`关联记录(单条)；`formType`=「填写内容」`update`填写指定字段/`create`新建关联记录。槽位一律存**控件 key**：
- `current`+`create`（＝「点击后当前记录，新建关联记录，关联字段「X」」）：`createFormField`=**当前表**内 link-record 字段 key，`createFormCode`=该字段 `options.sourceCode`；运行时打开该表单新建并挂回当前记录；单条且已有值时报「已有关联记录，无法重复添加」。
- `link-record`+`create`：`linkRecordField`=当前表 link-record 字段 key，`linkRecordTable`=其 sourceCode；`createFormField`=**关联记录表内**的 link-record 字段 key，`createFormCode`=其 sourceCode；运行时要求当前记录该关联字段**已有值**（否则报「“X”为空」），与 current 形态不是一回事，勿互套。
- 「点击后当前记录的【X】可填写/必填」= `current`+`update`+`updateFieldList[{key,attr,defaultVal}]`，且 `clickThen` 用 `form`（`execute`=点击直接跑流程无弹窗，仅用于「点击后直接执行」类）。

---

## 显示条件（showStatus）

### `always` — 始终显示

按钮在所有记录上都显示。

### `condition` — 条件显示

仅在满足条件的记录上显示按钮。推荐使用新格式（conditionsGroup）：

```python
button = {
  "showStatus": "condition",
  "conditionType": "and",        # 组间关系：and / or
  "conditionsGroup": [
    {
      "matchType": "and",        # 组内关系：and / or
      "showPop": False,          # 固定传 False（UI 状态字段）
      "queryItems": [
        {
          "field": "status_xxx", # 字段 model
          "rule": "eq",          # 使用 code，不能用 "=" 等符号
          "val": "pending",
          "type": "select",
          "valText": ""          # 空字符串，不要传 null
        }
      ]
    }
  ]
}
```

> ⚠️ **构建条件前必须阅读 `references/desform-filter-rules.md`**，其中包含完整的 rule 合法值列表、各字段类型对应可用规则、及常见错误写法对照表。直接使用 `=`、`!=` 等符号会导致前端报错。

---

## 图标

`icon` 字段必须使用 **Iconify** 格式：`{图标集}:{图标名}`。传裸字符串（如 `"check"`）无法渲染。

**常用图标速查（ant-design 集合）：**

| 含义 | icon 值 |
|------|---------|
| 确认/完成 | `ant-design:check-circle-outlined` |
| 加号/新建 | `ant-design:plus-outlined` |
| 编辑 | `ant-design:edit-outlined` |
| 删除 | `ant-design:delete-outlined` |
| 发送/邮件 | `ant-design:mail-outlined` |
| 上传 | `ant-design:upload-outlined` |
| 下载 | `ant-design:download-outlined` |
| 刷新 | `ant-design:reload-outlined` |
| 搜索 | `ant-design:search-outlined` |
| 设置 | `ant-design:setting-outlined` |
| 关闭 | `ant-design:close-circle-outlined` |
| 警告 | `ant-design:warning-outlined` |
| 信息 | `ant-design:info-circle-outlined` |
| 星标 | `ant-design:star-outlined` |
| 用户 | `ant-design:user-outlined` |
| 打印 | `ant-design:printer-outlined` |
| 导出 | `ant-design:export-outlined` |
| 链接 | `ant-design:link-outlined` |
| 眼睛/查看 | `ant-design:eye-outlined` |
| 锁 | `ant-design:lock-outlined` |

> 更多图标可在 [Iconify](https://icon-sets.iconify.design/) 搜索，选择 `ant-design` 集合。

---

## 预设颜色

```python
COLOR_BLUE   = 'rgb(33, 150, 243)'
COLOR_PURPLE = 'rgb(156, 39, 176)'
COLOR_INDIGO = 'rgb(63, 81, 181)'
COLOR_RED    = 'rgb(233, 30, 99)'
COLOR_ORANGE = 'rgb(255, 152, 0)'
COLOR_GREEN  = 'rgb(76, 175, 80)'
COLOR_CYAN   = 'rgb(0, 188, 212)'
```

---

## API 接口列表

| 操作 | 方法 | 路径 | 说明 |
|------|------|------|------|
| 创建按钮 | POST | `/desform/button/save` | 新建按钮 |
| 更新按钮 | POST | `/desform/button/update` | 更新按钮配置。⚠️ **是整体覆盖不是局部更新**：只发 `{id, designFormCode, note}` 会把 `label` / `clickThen` / `processId` / `conditionsGroup` / `showStatus` / `buttonFormConfig` **全部清成 null**，接口照样回 `success: true`（页面上按钮变成空白无名）。**必须先 `GET /desform/button/queryById?id=` 取整条、改完再整条 POST 回去**；`desform_button_utils.update_button` 已是这个姿势，裸调接口时要自己补 |
| 删除按钮 | DELETE | `/desform/button/remove?buttonId={id}&designFormCode={code}` | 删除按钮。⚠️ 实测（2026-09-03）必须同时传 `buttonId` 和 `designFormCode` 两个参数：只传 `id` 报 500「Required request parameter 'buttonId'」，补 `buttonId` 后又报缺 `designFormCode`。curl 示例：`curl -X DELETE ".../desform/button/remove?buttonId=xxx&designFormCode=my_form"` |
| 查询列表 | GET | `/desform/button/list` | 查询表单/视图的按钮列表 |
| 查询单个 | GET | `/desform/button/queryById` | 根据 id 查询详情 |
| 验证名称 | GET | `/desform/button/checkOnly` | 验证按钮名称是否重复 |
| 重排序 | POST | `/desform/button/resetSequence` | 批量更新按钮排列顺序 |
| 绑定视图 | POST | `/desform/button/addRelation` | 将按钮关联到指定视图。核对 2026-10-28：表单设置页的请求体是 `{"viewId": "...", "id": "<按钮ID>"}`，用的是 `id` 而不是 `buttonId`；**2026-10-28 本地实测：后端只认 `id`**。只传 `buttonId`（脚本旧写法）接口照样返回 success，但会往视图 `buttonList` 写入一个 `null`，此后该视图的 `removeRelation` 一律报 `Cannot invoke "String.equals(Object)" ... is null`。脚本已改为只发 `{viewId, id}`。清理历史脏数据：`GET /desform/view/queryById?id=<viewId>` 取 `buttonList`，去掉 null 后 `PUT /desform/view/updateViewConfig {"id":"<viewId>","buttonList":[...]}` |
| 解绑视图 | DELETE | `/desform/button/removeRelation` | 移除按钮与视图的绑定，query 参数为 `viewId` + `buttonId`（核对 2026-10-28）。`remove_button_from_view` 已对齐 |
| 重命名 | POST | `/desform/button/rename` | 核对 2026-10-28：只改名，请求体 `{"id": "...", "label": "新名称"}`。只改名称时可以用它，避免 `update` 整体覆盖的坑。工具函数 `rename_button(id, label)`；CLI `action: rename`，`update` 只带 `label` 时也自动走它 |
| 设为全局/取消全局 | POST | `/desform/button/setAllView` | 核对 2026-10-28：请求体 `{"id": "...", "allView": true/false}`，只切换 `allView`。工具函数 `set_button_all_view(id, all_view)`；CLI `action: set_scope` |
| 视图+按钮总表 | GET | `/desform/view/list?code={desformCode}` | 核对 2026-10-28：返回 `{viewList, buttonList}`，`viewList[i].buttonList` 是绑定在该视图上的**按钮 id 数组**。工具函数 `list_views_with_buttons(code)` 返回 `{viewList, buttonList}`（buttonList 按 seq 升序） |
| 翻译条件 | POST | `/desform/button/translateCondition` | 将条件表达式翻译为可读文本 |

### CLI 新增 action：rename / set_scope（2026-10-28）

入口 `scripts/list_view/desform_custom_button.py --json '<JSON>'`（其余参数同其它 action：`--api-base --token --tenant-id/--tenant-name --app-id/--app-name`，JSON 带 `code` 或 `worksheet`）。

| action | JSON 示例 | 行为 |
|------|------|------|
| `rename` | `{"action":"rename","code":"my_form","id":"<按钮ID>","label":"新名称"}` | 先 `checkOnly` 查重（排除自身，重名直接报错），再 `POST /desform/button/rename {id,label}`。只动名称 |
| `update`（只带 label） | `{"action":"update","code":"my_form","id":"<按钮ID>","label":"新名称"}` | 变更字段只有 `label` 时自动改走 `rename` 接口（结果里 `via: "rename"`）；带了其它字段仍走 `queryById` + `update` 整条回传 |
| `set_scope` 全局 | `{"action":"set_scope","code":"my_form","id":"<按钮ID>","allView":true}` | `setAllView(true)`，所有记录可见。不动视图绑定（与前端一致） |
| `set_scope` 指定视图 | `{"action":"set_scope","code":"my_form","id":"<按钮ID>","allView":false,"viewIds":["<视图ID>","待办"]}` | 先 `GET /desform/view/list?code=` 取当前绑定（以 `viewList[i].buttonList` 为准），再 `setAllView(false)`，然后按差集逐个 `addRelation`（新增）/ `removeRelation`（移除），每个视图一次请求，与前端一致。`viewIds` 每项先按视图 id 匹配，匹配不到再按视图名称匹配；同名或找不到会报错，且报错时不写库。`viewIds: []` 表示一个视图都不分配（卡片显示「未分配视图」）。`allView:false` 时不传 `viewIds` 会报错 |

`set_scope` 的 `allView` 必须是 JSON 布尔值（`true`/`false`），字符串 `"true"` 会报错。返回结果带 `added` / `removed` / `viewIds` / `viewNames`。

**通用请求参数（POST body / GET query）：**
- `designFormCode`：表单编码（必填）
- `viewId`：视图 ID（全局按钮传空串 `''`；**`/desform/button/save` 不能缺该键**，缺失时旧版后端报 "Id must not be null" 且按钮已写库）

---

## Python 工具函数（desform_button_utils.py）

```python
import sys
sys.path.insert(0, r'<skill目录>/scripts')
from desform_utils import init_api
from desform_button_utils import (
    create_button,
    update_button,
    delete_button,
    list_buttons,
    get_button,
    reorder_buttons,
    add_button_to_view,
    remove_button_from_view,
    rename_button,
    set_button_all_view,
    list_views_with_buttons,
)

# ⚠️ 敲敲云（租户 + 应用）工作表的按钮必须用 init_lowapp 带租户/应用头，
#    用 init_api（默认 X-Tenant-Id=1）会 401（2026-09-03 实测）：
# from desform_lowapp_utils import init_lowapp
# init_lowapp('<api_base>', '<token>', tenant_id=<租户ID>, app_id=<应用ID>)
init_api('<api_base>', '<token>')   # 仅普通表单设计器（无租户/应用两级）场景
```

### create_button

> **⚠️ "Id must not be null" 的真根因是请求体缺 `viewId`，与 `flowStatus` 无关**
>
> 后端 `save()` 先写库按钮，再 `findById(viewId)` 维护视图关系；`viewId` 为 null 时抛异常，但**按钮已写库**（盲目重试会产生重复按钮）。`create_button` 在 `view_id=None` 时已自动补 `viewId=''`，直接调接口时须自行带上。返回值中 `result.processId` 为后端自动生成的流程 ID；若需绑定已有流程，再调 `update_button` 将 `processId` 替换为目标流程 ID。需要按钮触发简流时仍要传 `flowStatus: True`。

```python
result = create_button(
    form_code='my_form',
    view_id='view_id_001',     # 传 None 则为全局按钮
    button={
        'label': '发送通知',
        'icon': 'ant-design:mail-outlined',   # Iconify 格式：{集合}:{图标名}
        'color': 'rgb(233, 30, 99)',
        'note': '向相关人员发送通知',
        'showStatus': 'condition',
        'clickThen': 'form',
        'flowStatus': True,    # 按钮需要触发简流时传 True
        'conditionType': 'and',
        'conditionsGroup': [...],
        'buttonFormConfig': {
            'formTable': 'current',
            'formType': 'update',
            'updateFieldList': [
                # key 必须是列的原始 key（无类型前缀），通过 get_form_fields 的 fields_map[name]['key'] 获取
                {'key': '1775716186788_712670', 'attr': 'required', 'defaultVal': ''}
            ]
        }
    }
)
# 返回 {'id': '...', 'processId': '...', ...}
```

### update_button

```python
update_button(
    button_id='btn_id_001',
    form_code='my_form',
    view_id='view_id_001',
    changes={'label': '新名称', 'color': 'rgb(76, 175, 80)'}
)
```

### list_buttons

```python
buttons = list_buttons(form_code='my_form', view_id='view_id_001')
# view_id=None 返回所有按钮（含全局按钮）
```

### reorder_buttons

```python
# 按 id 列表顺序重排序
reorder_buttons(['btn_id_003', 'btn_id_001', 'btn_id_002'])
```

### 视图绑定

```python
add_button_to_view(button_id='btn_id_001', view_id='view_id_002')
remove_button_from_view(button_id='btn_id_001', view_id='view_id_002')
```

### 重命名 / 使用范围 / 视图总表

```python
rename_button('btn_id_001', '新名称')            # POST /desform/button/rename {id,label}，不做查重
set_button_all_view('btn_id_001', True)          # POST /desform/button/setAllView {id,allView}
data = list_views_with_buttons('my_form')        # GET /desform/view/list?code=
# data['viewList'][i]['buttonList'] 是该视图绑定的按钮 id 数组
```

---

## 工作流关联说明

`execute` 和 `confirm` 模式必须关联工作流才能正常触发。工作流关联机制如下：

1. 调用 `create_button`（`flowStatus=True`）时，后端自动生成一个 `processId` 并随结果返回
2. 该 `processId` 是工作流的占位符，**工作流节点内容尚未配置**
3. 工作流节点（审批人、连线、条件等）需通过 **`jeecg-lowcode-miniflow` 技能** 完成配置

**完整流程：**

```
① 用本技能创建按钮（flowStatus=True）
        ↓
② 从返回结果中获取 processId
        ↓
③ 使用 jeecg-lowcode-miniflow 技能
   以该 processId 为 customProcessId 创建/配置工作流节点
```

**`form` 模式 + `flowStatus=False` 不需要工作流，可完全通过本技能的 API 自动完成。**

---

## 完整示例：创建一个"编辑指定字段"按钮

```python
import sys
sys.path.insert(0, r'<skill目录>/scripts')
from desform_utils import init_api
from desform_button_utils import create_button

init_api('https://your-api.com/jeecgboot', 'your-token')

# 创建一个"更新状态"按钮，仅在状态为"待处理"时显示
result = create_button(
    form_code='task_form',
    view_id='view_001',
    button={
        'label': '标记完成',
        'icon': 'ant-design:check-circle-outlined',
        'color': 'rgb(76, 175, 80)',
        'note': '将该任务状态更新为已完成',
        'showStatus': 'condition',
        'conditionType': 'and',
        'conditionsGroup': [
            {
                'matchType': 'and',
                'showPop': False,
                'queryItems': [
                    {
                        'field': 'select_1774xxx_status',
                        'rule': 'eq',
                        'val': 'pending',
                        'type': 'select',
                        'valText': ''
                    }
                ]
            }
        ],
        'clickThen': 'form',
        'flowStatus': False,
        'buttonFormConfig': {
            'formTable': 'current',
            'formType': 'update',
            'updateFieldList': [
                {
                    # key 是列原始 key（无前缀），通过 get_form_fields 的 fields_map[name]['key'] 取得
                    'key': '1774xxx_status',   # 不是 model "select_1774xxx_status"
                    'attr': 'required',
                    'defaultVal': 'done'
                }
            ]
        }
    }
)
print('按钮ID:', result.get('id'))
```

---

## 按钮的「权限说明」与「可用条件」（还原原应用的置灰＋提示）

原应用（明道云等）里按钮通常配了**可用条件**：条件不满足时按钮**置灰**，鼠标悬浮显示一句说明
（例：「状态为【草稿】，按钮可用」「合同审批通过后，可申请开发票」）。

**敲敲云没有置灰态** —— 自定义按钮只有「显示 / 不显示」两态（`showStatus: always | condition`）。
落地口径（2026-09-17 MEGA-项目管理 实测）：
- `note` 字段 = **那句说明原文**（前端渲染成按钮的悬浮提示）；
- 同时把「可用条件」配成 `showStatus: 'condition'` + `conditionsGroup`，条件不满足时按钮**不出现**，
  从源头挡住非法状态流转；
- `note` 默认会被填成按钮名（`{"label":"发起合同审批","note":"发起合同审批"}`），
  必须显式改写成说明文案，否则悬浮提示等于没写。

```python
update_button(button_id=b['id'], form_code='mj_contract', changes={
    'note': '状态为【草稿】，按钮可用',
    'showStatus': 'condition', 'conditionType': 'and',
    'conditionsGroup': [{'matchType': 'and', 'showPop': False, 'queryItems': [
        {'field': 'select_xxx', 'rule': 'eq', 'val': '草稿', 'type': 'select', 'valText': ''}]}],
})
```
多值用 `rule: 'in'` + **逗号串**（`val: '待启动,进行中,暂停'`）；数值字段（含公式/汇总）
用 `rule: 'gt'` + 数字（例：`待收款 > 0`）。

### 「在当前记录上新建关联记录」的按钮

原应用的「申请发票 / 登记收款」这类（点一下在当前合同下建一条开票记录/收款登记），
**不挂流程**，用：

```python
button = {
    'label': '申请发票', 'clickThen': 'form', 'flowStatus': False, 'allView': True,
    'showStatus': 'condition',
    'conditionsGroup': [{'matchType': 'and', 'showPop': False, 'queryItems': [
        {'field': 'select_审批状态', 'rule': 'eq', 'val': '审批通过', 'type': 'select', 'valText': ''}]}],
    'buttonFormConfig': {'formTable': 'current', 'formType': 'create',
                         'createFormField': '<当前表 link-record 字段的 key>',
                         'createFormCode': '<该字段 options.sourceCode>',
                         'updateFieldList': []},
}
```
`createFormField` 取**当前表**那个 link-record 字段的 `key`（不是 model），`createFormCode` 是它指向的表；
运行时在当前记录下新建并从关联控件挂回去（单条关联已有值时会被拒绝，多条关联则随便加）。


---

## 表单设置页「自定义按钮」菜单 vs 列表视图自定义动作（核对 2026-10-28）

**结论：两处是同一套数据，不是两套东西。** 表单设置页的「自定义按钮」菜单和列表视图里的「自定义动作 → 自定义按钮」读写的是同一批 `/desform/button/*` 记录。视图上只存绑定关系（`view.buttonList` = 按钮 id 数组）。两处的区别只在 UI 能做什么：

| 能力 | 表单设置页「自定义按钮」(vue2 设计器) | 列表视图自定义动作 / 宿主编辑抽屉 |
|------|------|------|
| 入口条件 | 菜单 `name:'custom-button'`，`ifShow: vm => !!vm.isLowApp`，只有零代码应用才有 | 列表视图设置 |
| 页面说明 | 标题「自定义按钮」，副标题「自定义在查看记录时可执行的按钮」 | — |
| 列表数据 | `GET /desform/view/list?code=` 的 `result.buttonList`，前端按 `seq` 升序 | `/desform/button/list` |
| 新建/编辑 | **本仓库不实现**，只向宿主发事件：`$emitSuper('emit-parent', {type:'custom-button:add', data:{}})` / `{type:'custom-button:edit', data:{record}}`。宿主打开编辑器后回发 `custom-button:opened`，保存成功后回发 `custom-button:success`，本页收到后刷新 | 编辑器负责全部字段（label/icon/color/note/showStatus/clickThen/flowStatus/confirmText/buttonFormConfig…） |
| 重命名 | 卡片「…」菜单 →「重命名」，回车或失焦后 `POST /desform/button/rename {id,label}`，Esc 取消 | 走 `update` |
| 删除 | 「…」→「删除按钮」，确认文案「确定要彻底删除该自定义按钮吗？删除后不可恢复！」，然后 `DELETE /desform/button/remove?buttonId=&designFormCode=`。和上文「实测 2026-09-03 需同时传两个参数」一致 | 同 |
| 使用范围 | 「使用范围」弹层：`所有记录`（allView=true）或 `应用于指定视图`（allView=false + 勾选视图），详见下方 | 视图绑定 |
| 排序 | **没有拖拽排序**，只按 `seq` 显示 | `resetSequence` |
| 启用/停用 | **没有启停字段或开关**。要让按钮不出现，只能删除，或者设成「指定视图」且一个视图都不勾（卡片显示「未分配视图」） | 同（ButtonInfo 里也没有 enabled 字段） |
| 颜色/图标展示 | 卡片统一用 iconfont `icon-btn3` 着 `color` 色，表头背景是 `color` 的 10% 透明度。**不渲染 `icon`（Iconify）字段**，所以 icon 在这里看不出对错 | 渲染 Iconify `icon` |

### 「使用范围」的写库逻辑

- 初始状态：`allView === true` 时显示为 `all`，否则为 `view`。已勾选的视图 = `viewList.filter(v => v.buttonList.includes(button.id))`。
- 在 `all` 和 `view` 之间切换时，调 `POST /desform/button/setAllView {"id": "<按钮ID>", "allView": true|false}`，同时把本地勾选清空。⚠️ 这里**不会**调 `removeRelation`，原来的视图绑定在后端可能还留着。从 `all` 切回 `view` 后，勾选框里显示的是空的。
- `view` 模式下每勾 / 取消一个视图，就立即调用一次接口：
  - 勾选：`POST /desform/button/addRelation {"viewId": "<视图ID>", "id": "<按钮ID>"}`
  - 取消：`DELETE /desform/button/removeRelation?viewId=<视图ID>&buttonId=<按钮ID>`
- 卡片正文文案：`所有记录` / `未分配视图` / `N视图：名1,名2`。

```
# 设为全局按钮
POST /desform/button/setAllView
{"id": "1790000000000000001", "allView": true}

# 改为只在某个视图显示
POST /desform/button/setAllView
{"id": "1790000000000000001", "allView": false}
POST /desform/button/addRelation
{"viewId": "1780000000000000009", "id": "1790000000000000001"}
```

### 运行态

本仓库（设计器 / 渲染器 GenerateForm）里 grep 不到 `clickThen`、`buttonFormConfig`、`/desform/button` 的运行态消费点（只有 formSetting 这两个文件）。按钮的显示条件判断、点击动作（execute/confirm/form）和流程触发都在宿主 JeecgBoot 前端（`useCustomButton.ts` 等）实现。行为以上文 `clickThen` 一节为准。
