# 打印设置

控制表单的打印功能。所有字段均存储在 `designConfig.config` 中，通过 `update_design_config` 修改。

> **想一键自动生成积木报表并关联打印？** 不要手动准备 URL 再填 `jmReportURL` —— 直接用
> `scripts/desform_jimureport.py`，它会自动建报表、按字段排版、回写 `allowJmReport`/`jmReportURL`。
> 详见 `references/desform-jimureport.md`。本文档仅用于**已有现成报表 URL**、只需开关打印的场景。

---

## config 字段说明

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `allowPrint` | boolean | `false` | 启用系统默认打印（启用后表单右上角显示打印图标；**敲敲云 lowApp 下该图标默认隐藏**，核对 2026-10-28，见文末） |
| `disabledAutoGrid` | boolean | `false` | 禁用自适应布局（打印时布局混乱时开启此项） |
| `allowJmReport` | boolean | `false` | 启用积木报表打印（高度自定义的打印效果） |
| `jmReportURL` | string | `""` | 积木报表地址（`allowJmReport=true` 时**必填**） |

---

## 字段联动关系

```
allowPrint=true  → 表单右上角出现打印图标
  └─ disabledAutoGrid=true  → 打印时禁用自适应布局（解决布局混乱问题）

allowJmReport=true  → 使用积木报表打印（独立于 allowPrint，两者可同时开启）
  └─ jmReportURL   → 必须填写积木报表的 URL
```

- `disabledAutoGrid` 与 `allowPrint` 无强制联动（配置中独立），但业务上仅在 `allowPrint=true` 时有意义
  - **补充（核对 2026-10-28）**：打印设置页只在 `allowPrint=true` 时才渲染「禁用自适应」开关；非 lowApp 设计器右侧「表单属性」里的同名开关则不依赖 `allowPrint`。运行时它的作用与 `allowPrint` 无关，见下文。
- `allowPrint` 和 `allowJmReport` 可以同时为 `true`，两种打印方式并存

---

## Python 操作示例

```python
from desform_utils import init_api, update_design_config

init_api('<api_base>', '<token>')

# 开启系统默认打印
update_design_config('my_form', {"allowPrint": True})

# 开启打印 + 解决布局混乱
update_design_config('my_form', {
    "allowPrint": True,
    "disabledAutoGrid": True,
})

# 开启积木报表打印
update_design_config('my_form', {
    "allowJmReport": True,
    "jmReportURL": "https://report.example.com/jmreport/view/123456",
})

# 同时开启两种打印
update_design_config('my_form', {
    "allowPrint": True,
    "allowJmReport": True,
    "jmReportURL": "https://report.example.com/jmreport/view/123456",
})

# 关闭所有打印
update_design_config('my_form', {
    "allowPrint": False,
    "allowJmReport": False,
})
```

---

## 注意事项

- `jmReportURL` 的来源取决于场景：
  - **一键生成场景**（用 `scripts/desform_jimureport.py`）：URL 由脚本自动生成并回填，格式为 `{{sysBasePath}}/jmreport/view/{reportId}`，**无需用户提供**。
  - **手动开关已有报表场景**（本文档）：URL 必须由用户提供真实地址，AI **不能猜测或伪造**一个不存在的报表 URL。
- `disabledAutoGrid` 同时影响表单编辑视图（非仅打印），开启后整个表单禁用自适应栅格
  - **更正（核对 2026-10-28）**：实际只作用于**移动端栅格**。：非 Word 风格下，`designMobileView=true` 或（`isMobile` 且 `!disabledAutoGrid`）时每列强制 `span=24`（单列堆叠）；`disabledAutoGrid=true` 则移动端保留原 `span`。PC 端渲染不受影响；`designMobileView=true` 时它也压不住；Word 风格不受影响。

---

## 核对补充（核对 2026-10-28）

### UI 项 → 键名

| UI 文案 | 控件 | 键名 | 显示条件 | 校验 |
|---|---|---|---|---|
| 启用打印 | el-switch，变更即保存 | `allowPrint` | 始终 | — |
| 禁用自适应 | el-switch，变更即保存 | `disabledAutoGrid` | `allowPrint=true` | — |
| 对接积木报表 | el-switch，变更即保存 | `allowJmReport` | 始终 | — |
| 积木报表地址 | el-input（placeholder「请输入积木报表地址」），失焦保存 | `jmReportURL` | `allowJmReport=true` | `required`，提示「积木报表地址必须填写」；不通过则不保存 |

- **scripts 侧同款校验：已支持（2026-10-28）**：整单保存前 `design_validators.validate_form_config` 检查 `allowJmReport=true` 时 `jmReportURL` 必填，为空抛 ValueError 不保存（`update_design_config('my_form', {"allowJmReport": True})` 会被拦下，需同时传 `jmReportURL`）。
- 菜单无条件显示，本页无 `isLowApp` 分支。保存链路同发布设置（整份 JSON `PUT /desform/edit`）。
- 默认值：`allowPrint=false / allowJmReport=false / jmReportURL='' / disabledAutoGrid=false`。

### 运行时显示条件

```
getShowPrint = window._FORCE_OPEN_PRINT_ === true
            || ( hasFunc('RECORD_SYS_PRINT') && (allowPrint || (allowJmReport && jmReportURL)) )
右上角图标区 v-show = window._CONFIG.forceShowPrint || !isLowApp
```

- **敲敲云（isLowApp）下，表单右上角的打印图标默认隐藏**（除非宿主设置 `window._CONFIG.forceShowPrint`），打印入口由宿主页面调用 `doPrint` 提供。文档上方"启用后表单右上角显示打印图标"仅对非 lowApp 成立。
- `RECORD_SYS_PRINT` 是「功能开关 → 记录 → 系统默认打印」（仅 lowApp 有此菜单）。`allowFunc` 不是数组时视为全开。
- 积木报表图标（`icon-jm-print`）需 `allowJmReport && jmReportURL`；系统打印图标需 `allowPrint`（或强制打印）。

### 打印行为

- `doPrint`：`allowJmReport=true` 且未传 `disableJmReport` 时**优先走积木报表**（URL 为空提示「当前表单已启用积木报表打印，但未配置积木报表地址！」）；否则走系统打印 `v-print '#printContent'`，并 `postParentMessage('event:beforePrint' / 'event:afterPrint')`。
- 积木报表 URL 拼接：先用 `replaceAllText` 替换 `{{变量}}`（如 `{{sysBasePath}}`），再追加 `?`/`&` + `id={dataId}&token={X-Access-Token}&procInstId={procInstId}`。所以 `jmReportURL` 里**不要自己带 `id`/`token`**。
- 积木报表只能在已有数据（编辑/查看）时使用：设计态或新增数据（无 `dataId`）会弹「当前为设计/新增数据模式，无法使用积木报表功能…」。

### 最小 config 片段

```json
{"allowPrint": true, "disabledAutoGrid": false,
 "allowJmReport": true, "jmReportURL": "{{sysBasePath}}/jmreport/view/123456"}
```
