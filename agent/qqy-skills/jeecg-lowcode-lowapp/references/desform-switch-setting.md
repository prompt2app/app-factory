# 功能开关（零代码应用专属）

**仅适用于零代码应用（isLowApp=true）的工作表。** 普通表单设计器中没有此选项。

操作前必须通过 `init_lowapp` 初始化（普通 `init_api` 不携带 `x-low-app-id` header，调用会失败）。详见 `references/desform-lowapp.md`。

---

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/desform/setting/getAllSetting?desformCode={code}` | 查询全部功能开关配置 |
| `POST` | `/desform/setting/saveBatch` | 批量保存配置（传对象数组） |

---

## 单条配置数据结构

```json
{
  "_id": null,
  "code": "SHOW_CREATE_BTN",
  "desformCode": "school_student",
  "enabled": true,
  "userAuth": 1,
  "viewAuth": 1,
  "viewIds": [],
  "createBy": null,
  "createTime": "2026-04-10 18:27:58",
  "updateBy": null,
  "updateTime": null
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `_id` | string \| null | 数据库主键（通常为 null，后端按 `desformCode+code` upsert） |
| `code` | string | 功能标识（全大写，见下方速查表） |
| `desformCode` | string | 工作表编码 |
| `enabled` | boolean | 是否启用（`hideSwitch=true` 的项此字段无实际效果） |
| `userAuth` | number | `1`=所有用户，`2`=仅管理员 |
| `viewAuth` | number | `1`=所有视图，`2`=指定视图（`hideViewRole=true` 的项无此字段） |
| `viewIds` | string[] | `viewAuth=2` 时生效，填视图 ID（非视图名称）；**不能为空数组** |

**关键：后端以 `desformCode + code` 为唯一键做 upsert**，`_id=null` 时也能正常保存。因此可以直接构造对象而无需先查询现有配置。

---

## 全量 code 速查表

### 工作表

| code | 显示名称 | 说明 | hideSwitch | hideRole | hideViewRole |
|------|---------|------|-----------|---------|-------------|
| `SHOW_CREATE_BTN` | 显示创建按钮 | 关闭后无法在工作表中直接创建记录，只能通过关联记录等方式创建 | — | ✓ | — |
| `IMPORT_DATA` | 导入 | 控制数据导入功能 | ✓ | — | ✓ |

> `hideSwitch=✓`：该项没有启用/禁用开关，只能配置使用范围（`enabled` 字段无意义）  
> `hideRole=✓`：该项没有使用范围配置  
> `hideViewRole=✓`：该项只有用户范围，没有视图范围（`viewAuth`/`viewIds` 无意义）

### 视图

| code | 显示名称 | 说明 | hideSwitch | hideRole | hideViewRole | 备注 |
|------|---------|------|-----------|---------|-------------|------|
| `VIEW_EXPORT` | 视图导出 | 批量操作中的导出功能需额外设置 | — | — | — | — |
| `BATCH_ACTION` | 批量操作 | **父级**，控制所有批量子功能 | — | ✓ | — | 见父子联动规则 |
| `BATCH_EDIT` | 编辑 | 批量编辑记录 | — | — | — | BATCH_ACTION 子级 |
| `BATCH_EXPORT` | 导出 | 批量导出记录 | — | — | — | BATCH_ACTION 子级 |
| `BATCH_REMOVE` | 删除 | 批量删除记录 | — | — | — | BATCH_ACTION 子级 |
| `BATCH_CUSTOM_BUTTON` | 执行自定义按钮 | 批量执行自定义按钮 | — | — | — | BATCH_ACTION 子级 |
| `BATCH_SYS_PRINT` | 系统默认打印 | ⚠️ **已被前端屏蔽**，API 仍可操作，建议不配置 | — | — | — | BATCH_ACTION 子级 |

### 记录

| code | 显示名称 | 说明 | hideSwitch | hideRole | hideViewRole |
|------|---------|------|-----------|---------|-------------|
| `RECORD_SHARE` | 记录分享 | — | — | — | — |
| `RECORD_COMMENT` | 记录讨论 | — | — | — | — |
| `RECORD_SYS_PRINT` | 系统默认打印 | 仅控制系统默认打印方式，不包含打印模板 | — | — | — |
| `FILES_DOWNLOAD` | 附件下载 | 控制附件的下载、分享、保存到知识（不含用户自行上传的附件） | — | — | — |
| `RECORD_LOGS` | 记录日志 | — | ✓ | — | — |

---

## 父子联动规则

`BATCH_ACTION` 是父级，其子级为：`BATCH_EDIT`、`BATCH_SYS_PRINT`、`BATCH_EXPORT`、`BATCH_REMOVE`、`BATCH_CUSTOM_BUTTON`

**规则（前端行为；`save_switch_settings` 已自动支持，2026-10-28）：**

1. **父级 enabled 变更时** → 所有子级（含 UI 已屏蔽的 `BATCH_SYS_PRINT`）继承相同的 `enabled` 值  
   → 脚本：只传 `{'code': 'BATCH_ACTION', 'enabled': ...}` 即可，自动带上 5 个子级；某个子级显式给了 `enabled` 时以显式值为准

2. **最后一个子级被禁用时** → 父级自动禁用  
   → 计数按前端口径：5 个子级（含 `BATCH_SYS_PRINT`）在本次提交后全部关闭才关父级；只关 4 个可见子项而 `BATCH_SYS_PRINT` 仍开启时父级不动  
   → 调用方显式给了父级 `enabled` 时以显式值为准

3. **子级打开不会反向打开父级**（与前端一致）

**AI 操作原则：** 直接调用 `save_switch_settings`，每项只给 `code` + 要改的字段；函数内部先 `get_switch_settings` 取现状再合并，联动自动处理。确需绕过联动时传 `linkage=False`。

---

## viewAuth 约束

- `viewAuth=2` 时，`viewIds` **不得为空**（前端会阻止保存并提示「请至少选中一个视图！」）；`save_switch_settings` 遇到这种情况抛 `ValueError`，不发请求
- `viewAuth` 从 2 切换为 1 时，`viewIds` 自动清空（`save_switch_settings` 会自动清成 `[]`）
- 视图 ID 来源：`query_list_views(code)` 返回的每项的 `id` 字段

```python
from desform_utils import query_list_views
views = query_list_views('my_form')
# [{'id': '...', 'name': '默认视图', 'type': 'table'}, ...]
```

---

## Python 操作示例

```python
import sys
sys.path.insert(0, r'<skill目录>/scripts')
from desform_lowapp_utils import init_lowapp, get_switch_settings, save_switch_settings

init_lowapp('<api_base>', '<token>', tenant_id=<tenant_id>, app_id='<app_id>')

# ── 方式一：只给 code + 要改的字段（推荐）──────────────────────
# 函数内部先查现状，用原对象覆盖 enabled/userAuth/viewAuth/viewIds 后提交；
# 现状里没有的 code 用前端默认值 {enabled: True, userAuth: 1, viewAuth: 1, viewIds: []}

# 禁用「显示创建按钮」
save_switch_settings('my_form', [{'code': 'SHOW_CREATE_BTN', 'enabled': False}])

# 关闭批量操作：只传父级，自动同步 5 个子级（含 BATCH_SYS_PRINT）
save_switch_settings('my_form', [{'code': 'BATCH_ACTION', 'enabled': False}])

# 开启批量操作但保持批量删除关闭（显式给出的子级值优先）
save_switch_settings('my_form', [
    {'code': 'BATCH_ACTION', 'enabled': True},
    {'code': 'BATCH_REMOVE', 'enabled': False},
])

# 不要联动，只提交传入项
save_switch_settings('my_form', [{'code': 'BATCH_ACTION', 'enabled': False}], linkage=False)

# ── 方式二：查询后修改（传完整对象也可以）─────────────
settings = get_switch_settings('my_form')

# 将「视图导出」限制为仅管理员、指定视图
from desform_utils import query_list_views
views = query_list_views('my_form')
view_id = views[0]['id']  # 取第一个视图 ID

export_item = next(s for s in settings if s['code'] == 'VIEW_EXPORT')
export_item['userAuth'] = 2   # 仅管理员
export_item['viewAuth'] = 2   # 指定视图（viewIds 为空会抛 ValueError）
export_item['viewIds'] = [view_id]
save_switch_settings('my_form', [export_item])
```

---

## 注意事项

- `BATCH_SYS_PRINT` 已被前端屏蔽，前端不显示此项，建议不主动配置（**单独**改它无意义）；但父级 `BATCH_ACTION` 联动时前端会把它和其他子级一起改写（核对 2026-10-28）
- `IMPORT_DATA` 和 `RECORD_LOGS` 没有启用/禁用开关，`enabled` 字段写入无效果，只能配置 `userAuth`/`viewAuth`
- `saveBatch` 每项需包含 `_id`（可为 null）、`desformCode`、`code`、`enabled`、`userAuth`、`viewAuth`、`viewIds`，以及 `createBy/createTime/updateBy/updateTime`（可均为 null）；`save_switch_settings` 会按前端方式（查询原对象覆盖四字段）自动补齐，调用方只需给 `code` + 要改的字段（2026-10-28）
- 功能开关配置不受 `update_design_config` 管理，两者是独立系统

---

## 核对补充（核对 2026-10-28）

> 后端行为（如 upsert 唯一键）前端看不出来，不在本节核对范围。

### 入口与可见性

- 菜单项 `name: 'functional-switch'`、文案「功能开关」，`ifShow: vm => !!vm.isLowApp`：只有零代码应用才出现，与本文开头一致。
- 页面标题「功能开关」，副标题「设置启用的系统功能和使用范围」；`displayOnly=true` 时整个表单禁用。
- 三张卡片的标题依次为「工作表 / 视图 / 记录」，code 与上方速查表一致，且 hideSwitch/hideRole/hideViewRole 标记也一致。

### 问号提示原文（`tips`）

| code | 提示 |
|------|------|
| `SHOW_CREATE_BTN` | 在工作表右上方显示的创建记录按钮。关闭后，则无法直接在工作表中创建记录，只能通过关联记录等其他位置创建 |
| `BATCH_SYS_PRINT` | 仅控制系统默认的条形码/二维码打印功能。不包含配置的打印模板 |
| `RECORD_SYS_PRINT` | 仅控制系统默认提供的打印方式，不包含打印模版 |
| `FILES_DOWNLOAD` | 可以控制附件的下载、分享、保存到知识（不包含用户自行上传的附件） |

`VIEW_EXPORT` 没有问号提示，它的灰字「（批量操作中的导出功能需额外设置）」直接写在 label 里。

### 「使用范围」弹层

- 弹层标题「使用范围」，分两组：
  - **用户**：`userAuth` 取 `1`「所有用户」或 `2`「仅管理员」。
  - **视图**：`viewAuth` 取 `1`「所有视图」或 `2`「应用于指定视图」，选 2 后可勾选视图（勾选值为 `view.id`）。`hideViewRole` 项不显示「视图」这一组。
- 列表右侧的状态文案：
  - `hideViewRole` 项显示「所有用户 / 仅管理员」；
  - 其他项在 `viewAuth=1` 或 `viewIds` 为空时显示「所有视图」，否则显示「N个视图」。
- `userAuth=2` 时，label 后会出现橙色闭眼图标，悬浮提示「仅管理员可见」。
- 视图候选列表来自 `GET /desform/view/queryByCode?code={desformCode}`，取返回项的 `id`/`name`。

### 默认值与保存时机

- 某 code 在 `getAllSetting` 里没有数据时，前端用的默认 model 是 `{enabled: true, userAuth: 1, viewAuth: 1, viewIds: []}`。所以「未配置」等同于「全部开启、所有用户、所有视图」。
- **自动保存，没有保存按钮**：model 任一字段变化后防抖 500ms 调 `saveBatch`。以下情况不保存：
  - `viewAuth=2` 但 `viewIds` 为空；
  - `enabled`、`userAuth`、`viewAuth`、`viewIds` 都没变。
- 前端提交的单条数据 = `Object.assign({}, getAllSetting 返回的原对象, {enabled, userAuth, viewAuth, viewIds})`。也就是说 `_id`、`code`、`desformCode`、`createBy` 等字段都会原样回传。脚本直接构造对象时至少要带 `code` 和 `desformCode`。
- `viewAuth` 切回 1 时，前端会立刻把 `viewIds` 清成 `[]`。`save_switch_settings` 已对齐（2026-10-28）。
- 在弹层外点击时，如果 `viewAuth=2` 且一个视图都没勾，会提示「请至少选中一个视图！」并阻止弹层关闭。

### 请求与响应

```
GET  /desform/setting/getAllSetting?desformCode=my_form
→ {"success": true, "result": [ {单条配置}, ... ]}

POST /desform/setting/saveBatch
[
  {"_id": null, "code": "BATCH_ACTION", "desformCode": "my_form", "enabled": false, "userAuth": 1, "viewAuth": 1, "viewIds": []},
  {"_id": null, "code": "BATCH_EDIT",   "desformCode": "my_form", "enabled": false, "userAuth": 1, "viewAuth": 1, "viewIds": []}
]
→ {"success": true, "result": [ 保存后的每条记录 ]}
```

前端拿 `result` 按 `code` 替换本地列表。如果返回了本地列表里没有的 code，会提示「数据异常，已重新加载」并重新查询。

### 父子联动细节

- `groupCfg.BATCH_ACTION.children` = `BATCH_EDIT, BATCH_SYS_PRINT, BATCH_EXPORT, BATCH_REMOVE, BATCH_CUSTOM_BUTTON`，**包含 UI 已屏蔽的 `BATCH_SYS_PRINT`**。所以：
  - 父级开关变化时，saveList = 父级 + 5 个子级，`BATCH_SYS_PRINT` 也会被改成同一个 `enabled`；
  - 「批量操作」后面的灰色计数 `已开启数/5` 也把 `BATCH_SYS_PRINT` 算进去了，所以 UI 上最多看到 4 个子项，分母却是 5。
- 「最后一个子级被关闭则父级一起关闭」：判断条件是 `groupSize[parent][0] - 1 === 0`，即关闭前已开启的子级只剩 1 个（算上 `BATCH_SYS_PRINT`）。如果 DB 里 `BATCH_SYS_PRINT=true`，在 UI 上把 4 个可见子项全关掉，父级也**不会**自动关闭。
- 子级打开**不会**反向把父级打开（只有 `!settingData.enabled` 分支会处理父级）。
- 以上联动 `save_switch_settings(..., linkage=True)`（默认）已全部实现（2026-10-28）；前端在「子级本来就是关闭、只改了 userAuth」时也会按计数误关父级，脚本不复刻这个问题：只有本次显式关闭了子级、且提交后 5 个子级全部关闭时才关父级。
- 子项只在「开启子级数 > 0」且分组展开时才显示。父级关闭后，`collapse` 跟着设为 `false`，子项收起不显示；父级打开时再展开。

### 运行态如何使用

- 渲染器通过 prop `allowFunc: Array`（**已开启的 code 列表**，由宿主应用算好后传入）判断开关，逻辑是 `hasFunc(code) = !Array.isArray(allowFunc) || allowFunc.includes(code)`。不传 `allowFunc` 时视为全部开启。
- 本仓库里只有 `RECORD_SYS_PRINT` 被消费：`funcOpenPrint = hasFunc('RECORD_SYS_PRINT')`，打印按钮的显示条件是 `funcOpenPrint && (config.allowPrint || (config.allowJmReport && config.jmReportURL))`；`window._FORCE_OPEN_PRINT_ === true` 时强制显示。另外 lowApp 下外层还有 `v-show="globalForceShowPrint || !isLowApp"`（`window._CONFIG.forceShowPrint`）。
- 其余 code（创建按钮、导入、导出、批量、分享、讨论、附件下载、日志）在本仓库里 grep 不到消费点，是由宿主 JeecgBoot 前端（列表/详情页）读取的。`userAuth`/`viewAuth` 如何换算成 `allowFunc`，同样由宿主或后端完成。

### 前端小缺陷（只作提示，不影响 API 调用）

- 保存失败分支调用的是 `this.$message.waring(...)`（拼写错误），会再抛 TypeError，导致后面的 `loadSettingList()` 不执行。UI 上保存失败时可能看不到提示，也不会回滚，需要手动刷新确认。
