# 业务规则（bizRuleConfig）参考文档

业务规则存储在 `config.bizRuleConfig` 中，是一个规则数组。规则在**前端填报时实时计算**，当条件满足时执行指定动作（显示/隐藏/必填/锁定等）。

---

## 执行时序与冲突处理（源码验证）

> 源码：`src/mixins/generate/BizRulesMixins.js`

**执行顺序：按数组顺序依次执行**，规则内部分为 4 类依次处理：`normalConfig`（显示/隐藏/编辑/只读）→ `requiredConfig`（必填）→ `checkConfig`（MESSAGE 提示）→ `lockConfig`（锁定记录）。

**冲突规则：后执行者覆盖**。若规则 A（索引 0）对字段 X 执行 SHOW，规则 B（索引 1）对同一字段 X 执行 HIDE，最终结果是 HIDE（后者赢）。因此规则顺序有业务含义，配置时需注意。

### 运行态执行细节（核对 2026-10-28）


1. **预过滤**（`filterRuleConfig`），不合格的规则**静默跳过、不报错**：
   - `enabled` 为假，或 `rules` / `actions` 不是数组 → 整条跳过；
   - 条件项除 `EMPTY`/`NOT_EMPTY`/`VALUE_CHANGE`（`noValue`）外，`value` 过滤空值后为空的**被丢弃**；条件全被丢弃 → 整条跳过；
   - 动作项除 `LOCK` 外，`value` 为空（空数组 / 空字符串）的被丢弃；动作全被丢弃 → 整条跳过；
   - 同一条规则内**同类型动作会被合并**：数组型 value 拼接；`MESSAGE` 的字符串用中文分号 `；` 连接。
2. **分类**：一条规则按其动作类型被放进 `normalConfig`（SHOW/HIDE/EDIT/READONLY/SHOW_TAB_PANE/HIDE_TAB_PANE/CLEAN_VALUE）、`requiredConfig`（REQUIRED）、`checkConfig`（MESSAGE）、`lockConfig`（LOCK）；一条规则含多类动作时会**同时进入多个分类**。
3. **触发方式**：normal / required 两类，每条规则各建一个 watch，监听「条件字段 + `valueType:"field"` 的比较字段」拼接后的值，**防抖 300ms**，且 `immediate: true`——**表单加载完立即执行一次**。
4. **条件不满足时 = 还原初始状态**（「第三版」逻辑）：加载时把动作目标字段的 `hidden/disabled/readonly/required` 存为初始状态（`saveWidgetsInitialStatus`，tab 页动作取 `.` 前的 tabs model）；条件不满足时延迟 50~150ms（按 CPU 核数）还原。还原前会检查该字段最近一次被业务规则改动的时间，若在 `waitTime + 200~800ms` 内被**其他规则**改过则**放弃还原**——所以多条规则改同一字段时，「后者赢」只是近似，存在时间窗竞争。
5. **未知 `rule` 名直接 `continue` 跳过**：`AND` 时剩下的条件全通过即为真；若所有条件都是未知名，循环结束返回 `matchType === 'AND'` → **恒真**。这正是下文 `NE_FIELD` 实测「条件恒真」的原因。

### 生效时机（核对 2026-10-28）

| 动作类别 | 新增 | 编辑 | 查看（详情） | 说明 |
|---|---|---|---|---|
| SHOW/HIDE/EDIT/READONLY/TAB/CLEAN_VALUE/REQUIRED | ✅ | ✅ | ✅ | `GenerateForm` 的 `data` watcher 里无条件调用 `initialRuleConfig`，不区分 action |
| `MESSAGE` | ✅ | ✅ | — | 作为 el-form `validator` 挂在**条件字段**上，表单校验（提交）及字段触发校验时执行；查看态不提交即不触发 |
| `LOCK` | ❌ | ✅ | ✅ | 仅在 `mounted` 且**非新增、非预览**时，用**已保存的数据**（`this.value`）判断一次，**不随填写实时变化**；命中后整表单只读并显示锁定标记，向宿主抛 `locked-change` 事件 |

> ⚠️ `CLEAN_VALUE` 也走 `immediate` 首次执行：**编辑已有记录时若加载时条件即满足，目标字段的已存值会被清空为 null**（无还原逻辑）。配置「清空值」时，条件应尽量用 `VALUE_CHANGE` 或只在填写过程中才会成立的条件。

> ⚠️ `VALUE_CHANGE` 的旧值按**条件字段 model** 存在表单实例的同一个 Map 里，首次计算记录旧值并返回 false（加载时不触发）。**多条规则对同一字段用 `VALUE_CHANGE` 时，先执行的那条会刷新旧值，后面的规则看到「没变化」而不触发**——同字段的值变化动作应合并进一条规则。

---

## 子表字段支持（源码验证）

> ⚠️ **核对 2026-10-28 更正**：原文「条件支持 `subTableModel.fieldModel` 格式、取 `.` 前半段监听」**与实际行为不符**。`model.includes('.')` 的拆分只出现在 `saveWidgetsInitialStatus` 里处理**动作 value**（用于 `tabsModel.paneName`），条件求值直接取 `models[rule.model]`，没有任何 `.` 处理。

实际行为：

- **可选字段范围**：主表普通字段 + `sub-table-design`（子表整体）+ 一对一子表字段（`modelType:"sub_one2one"`）；**子表内的列（`isSubItem`）不会出现在条件和动作的下拉里**，因此**不支持以子表某列作为条件或动作目标**。另排除 `barcode`、`capital-money`、`color`、`saveType:"view"` 的 `link-field`。
- **子表整体作条件**：`sub-table-design` 和 `isSubTable` 的 `link-record` 只能用 `EMPTY` / `NOT_EMPTY` / `VALUE_CHANGE`。
- **子表整体作动作目标**：可以，子表 model 在 `widgets` 中，可被 SHOW/HIDE/EDIT/READONLY/REQUIRED/CLEAN_VALUE 选中。
- **一对一子表字段**（LHZP-479）：存在时下拉按「主表字段 / 一对一子表（子表名）」分组展示，分组仅影响展示，**不改变字段 model**；一对一字段与主表字段用法相同。

---

## formula 字段支持的操作符（源码验证）

公式字段支持的 rule 操作符取决于其 `options.type`：

| formula 的 `options.type` | 支持的操作符 |
|---|---|
| `"number"` | `EQ` `NE` `GT` `GE` `LT` `LE` |
| `"date"` | `DATE_LT` `DATE_LE` `DATE_GT` `DATE_GE` |
| 其他类型 | ~~❌ 不支持作为条件字段~~ |

> **核对 2026-10-28 更正**：上表只列了「专属」操作符。按各算子的适用范围，formula 无论 `options.type` 为何都还有 `EQ` `NE`（只排除子表/上传）、`EMPTY` `NOT_EMPTY`（只排除 switch）、`VALUE_CHANGE`（无 filter）。因此 formula 其他类型**可以作条件**，可用 `EQ`/`NE`/`EMPTY`/`NOT_EMPTY`/`VALUE_CHANGE`；formula 不会出现 `IN`/`BEFORE` 等文本算子（`filterString` 显式排除 formula，:26-29）。

---

## ⚠️ 与 desform-filter-rules.md 的关键区别

业务规则的 `rule` 字段与数据过滤条件（`desform-filter-rules.md`）**是完全不同的两套体系，不可混用**：

| 对比项 | 业务规则（本文档） | 数据过滤条件 |
|---|---|---|
| 命名格式 | **全大写**，如 `EQ` `IN_ONE_OF` | **全小写**，如 `eq` `in` |
| 执行位置 | 前端实时计算（填报时） | 后端数据库查询 |
| `IN` 的含义 | 字符串**包含**（substring） | ❌ 不存在此写法 |
| 列表匹配 | `IS_ONE_OF` / `IN_ONE_OF` | `in` / `not_in` |
| 开头/结尾匹配 | `BEFORE` / `AFTER` | `right_like` / `left_like` |
| 独有规则 | `VALUE_CHANGE` `IN_ALL_OF` `DATE_*` | `range` `like` `linkage` |

**常见混淆错误**：用 `"in"` 代替 `"IS_ONE_OF"` → 规则永远不生效，且不报错。

---

## bizRuleConfig 数组结构

```json
[
  {
    "name": "规则1",
    "enabled": true,
    "matchType": "AND",
    "rules": [ /* 条件数组 */ ],
    "actions": [ /* 动作数组 */ ]
  }
]
```

### matchType（条件关系）

| 值 | 含义 |
|---|---|
| `"AND"` | 且——所有条件全部满足 |
| `"OR"` | 或——满足任意一个条件 |

### 规则对象完整字段（核对 2026-10-28）


| 字段 | 类型 | 设计器默认 | 说明 |
|---|---|---|---|
| `name` | string | `"规则N"`（N = 现有 `规则\d+` 最大值 + 1） | 必填（抽屉表单校验「规则名称必须填写」）；列表上直接改名时会**去掉所有空白和换行**并立即保存 |
| `enabled` | boolean | `true` | 运行态只认真值，`false`/缺省 → 规则不执行 |
| `matchType` | `"AND"`\|`"OR"` | `"AND"` | **整条规则只有一个**，作用于全部条件；**不支持条件分组 / 嵌套 and-or**（只有 AND/OR 两个值，界面只在第 2 个条件前给下拉） |
| `rules` | array | `[]` | 保存时至少 1 条（「请至少添加一个筛选条件」） |
| `actions` | array | `[]` | 保存时至少 1 条（「请至少添加一个动作」） |

- 新增条件项默认：`{"model": <选中字段>, "rule": <该字段可用算子的第一个>, "valueType": "fixed", "value": []}`；字段无可用算子时提示「无可用条件」。
- 新增动作项默认：`MESSAGE` → `value: ""`，其余 → `value: []`；切换到/离开 `MESSAGE` 时 value 会被重置。
- 切换算子时：有值算子之间互切保留已填值（非多值场景只保留第一个）；在有值算子与无值算子（`EMPTY/NOT_EMPTY/VALUE_CHANGE`）之间切换会清空 `value`。
- 运行态会在**克隆副本**上加 `_id`（`biz-rule-N`），不会回写到设计 JSON。

### 启用 / 停用 / 复制 / 删除 / 排序（核对 2026-10-28）

| 操作 | 行为 |
|---|---|
| 启用/停用 | 卡片右上角开关，改 `enabled` 后**立即保存** |
| 复制 | 深拷贝整条规则，`name` 追加 `_复制`，**push 到数组末尾**并立即保存 |
| 删除 | 二次确认后 `splice` 并立即保存 |
| 编辑 | 抽屉提交后按原索引 `splice` 替换；新增则 push 到末尾 |
| 排序 | **设计器没有拖拽/上移下移**；顺序 = 数组顺序，只能通过 API 直接调整数组顺序 |

### 保存接口与落库键名（核对 2026-10-28）

- 落库位置：`desformDesignJson`（字符串化的整份设计 JSON）→ `config.bizRuleConfig`；默认值 `[]`，加载时非数组会被规范为 `[]`。
- 表单设置页的保存是**整份设计 JSON 一起提交**：`FormSettingBox` 抛出 `save({designJson})`，独立开发页用 `PUT /desform/edit`，body `{id, desformDesignJson, updateCount, ...}`，`updateCount` 为乐观锁版本号，保存后需用返回的新值。前端没有单独的「保存业务规则」接口。

---

## 条件项（rules 数组元素）

```json
{
  "model": "input_1774607211242_327900",
  "rule": "EQ",
  "valueType": "fixed",
  "value": ["待审核"],
  "valueText": "待审核"
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `model` | ✅ | 字段的 model（从 `get_form_fields` 获取） |
| `rule` | ✅ | 条件操作符，见下表，**全大写** |
| `valueType` | ✅ | 值类型：`"fixed"` \| `"field"`（`"system"` 见下方更正，业务规则不可用） |
| `value` | ✅ | 值数组（无值规则传 `[]`；`MESSAGE` 动作传字符串） |
| `valueText` | — | 值的展示文本（可省略，不影响逻辑）；固定值由控件翻译回填，列表卡片优先展示它 |

> **核对 2026-10-28 补充——各算子对 `value` 的求值语义**：
> - `EQ`：字段值是数组时要求**集合完全相等**（长度相同且交集 = value）；标量时 value 中**任一相等**即真；字段为空 → false。`NE` = `!EQ`，**字段为空时 `NE` 为真**。
> - `GT/GE/LT/LE`：JS 原生 `>`/`<` 比较，value 中任一满足即真；字段为空 → false。
> - `IN/BEFORE/AFTER`：`includes`/`startsWith`/`endsWith`，任一满足即真；`NOT_IN/NOT_BEFORE/NOT_AFTER` 是「value 中**存在一个**不满足」即真（多值时是 OR 语义，不是「全部都不」）；字段为空 → 全部 false。
> - `IS_ONE_OF`：字段值（可为数组）中任一项在 value 里即真；`NOT_IS_ONE_OF` 要求字段非空。
> - `IN_ONE_OF`：有交集即真；`NOT_IN_ONE_OF` 要求字段非空且无交集；`IN_ALL_OF`：value 全部在字段值中。
> - `DATE_*`：两边都经 `moment(x).toDate().getTime()` 比较，value 中任一满足即真。
> - `valueType:"field"`：比较值 = `models[value[0]]`，**只取第一个字段**的当前原始值。设计器里：条件字段或候选字段任一为 `link-record` 时，只能选**同 `sourceCode` 的关联记录**字段。

### valueType 三种类型

| valueType | 含义 | value 格式 |
|---|---|---|
| `"fixed"` | 固定值 | `["值1", "值2"]`（多值时满足任意一个） |
| `"field"` | 字段值（与另一个字段的值比较） | `["other_field_model"]` |
| ~~`"system"`~~ | ~~系统变量~~ | ~~`["sysUserCode"]`~~ —— 见下方更正 |

> **核对 2026-10-28 更正：业务规则不支持 `valueType:"system"`**。
> - 设计器：`RuleItem` 的 `valueTypes` 默认只有 `['fixed', 'field']`，`RuleDrawer` 未传该 prop，下拉里**没有「系统变量」选项**；`system` 分支模板只在其他调用方（如 `DataLinkageDialog` 传 `:valueTypes`）中可达。
> - 运行态：`checkBizRule` 只对 `valueType === 'field'` 做取值替换，`system` 会把 `"sysUserCode"` 当**字面字符串**比较，不会解析为当前用户。
> - 结论：下方系统变量表是 `RuleItem` 组件的通用选项（数据联动等场景），**不要写进 `bizRuleConfig`**。

> ⛔ **不要发明 `NE_FIELD` / `EQ_FIELD` 这类带 `_FIELD` 后缀的算子名**（2026-09-28 实测）。
> **算子（`rule`）只有下方词表里那几个**，「和另一个字段比」是靠 `valueType:"field"` 表达的，
> 两者是**两个正交的档**，不要揉进同一个字符串：
> - ✅ 正确的字段间比较：`{"rule":"NE","valueType":"field","value":["<裸 model>"],"valueText":"$<裸 model>$"}`
> - ❌ `{"rule":"NE_FIELD","valueType":"field", ...}` —— 算子名不在词表内，**前端匹配不上**。
>
> **失败形态特别隐蔽**：它不报错、不置灰、回读也一切正常，而是**条件恒真**——
> 「合同金额 ≠ 应收金额汇总」这条校验，在两边都是 50000 时照样弹红字。
> 排查时把每条规则的 `rule` 拿去和下方词表对一遍，**词表里没有的就是写错了**。

> ⚠️ **`valueType="field"` 的 `value` 必须写「裸 model」，不能带 `$...$` 包裹**（2026-09-17 实测）：
> 正确 `{"valueType":"field","value":["summary_1789629720122_806986"],"valueText":"$summary_1789629720122_806986$"}`，
> 写成 `"value":["$summary_...$"]` 时**设计器解析不了，条件处直接显示「字段已删除」**（用户截图报障）。
> 注意与 `expression`（公式）相反——公式里必须 `$model$`，业务规则 `value` 里必须裸 model，`valueText` 才是 `$model$`。
>
> 核对 2026-10-28：核对一致——列表卡片对 `field` 类型按 `widget.model === value` 精确查找，找不到即显示「字段已删除」；运行态 `models["$xxx$"]` 取到 `undefined`，条件按空值计算。另：`field` 类型卡片展示**不使用** `valueText`，`valueText` 写不写都不影响。

**系统变量可选值**（`RuleItem` 组件 `valueType="system"` 时 `value[0]` 的合法值；⚠️ 业务规则不可用，见上方更正）：

| 变量 | 含义 |
|---|---|
| `sysUserCode` | 当前登录人编码（username） |
| `sysUserId` | 当前登录人 ID |
| `sysUserName` | 当前登录人名称 |
| `sysOrgId` | 当前登录人的部门 ID |
| `sysOrgCode` | 当前登录人的部门编码 |
| `sysRoleCode` | 当前登录人的角色编码 |
| `sysDate` | 当前日期（yyyy-MM-dd） |
| `sysTime` | 当前日期时分秒 |

---

## 条件操作符（rule）完整表

### 通用规则（适用于大多数字段，除 switch）

| rule | 中文 | 是否需要 value |
|---|---|---|
| `EMPTY` | 为空 | ❌（传 `[]`） |
| `NOT_EMPTY` | 不为空 | ❌（传 `[]`） |
| `VALUE_CHANGE` | 值发生变化 | ❌（传 `[]`） |

> **注意**：`switch` 控件**不支持** `EMPTY` / `NOT_EMPTY`（与 filter-rules 的 `switch` 行为不同）。

### 字符串类字段（input / textarea / auto-number / phone / email 等）

| rule | 中文 | 说明 |
|---|---|---|
| `EQ` | 等于 | |
| `NE` | 不等于 | |
| `IN` | 包含（substring） | ⚠️ 此处是"字符串包含"，不是列表匹配 |
| `NOT_IN` | 不包含 | 同上 |
| `BEFORE` | 开头是 | 等价于 filter 的 `right_like` |
| `NOT_BEFORE` | 开头不是 | |
| `AFTER` | 结尾是 | 等价于 filter 的 `left_like` |
| `NOT_AFTER` | 结尾不是 | |

### 数值类字段（number / integer / money / rate / slider / formula[number] / summary）

| rule | 中文 |
|---|---|
| `EQ` | 等于 |
| `NE` | 不等于 |
| `GT` | 大于 |
| `GE` | 大于等于 |
| `LT` | 小于 |
| `LE` | 小于等于 |

### 日期类字段（date / formula[date]）

| rule | 中文 | 说明 |
|---|---|---|
| `DATE_LT` | 早于 | 不含等于 |
| `DATE_LE` | 早于等于 | |
| `DATE_GT` | 晚于 | 不含等于 |
| `DATE_GE` | 晚于等于 | |

### 单选类字段（radio / 单选 select-user / 单选 select-depart / 单选 org-role / 单选 link-record）

| rule | 中文 | 说明 |
|---|---|---|
| `IS_ONE_OF` | 是其中一个 | value 可传多个值，满足其一即触发 |
| `NOT_IS_ONE_OF` | 不是其中一个 | |

> `select-user`/`select-depart`/`org-role` 的单选/多选由 `options.multiple` 决定。
> `link-record` 的单选/多选由 `options.showMode` 决定（`"single"` = 单选，`"many"` = 多选）。

### 多选类字段（checkbox / 多选 select / 多选 select-user / 多选 select-depart / 多选 link-record）

| rule | 中文 | 说明 |
|---|---|---|
| `IN_ONE_OF` | 包含其中一个 | 字段值与 value 有交集即触发 |
| `NOT_IN_ONE_OF` | 不包含任何一个 | 没有交集才触发 |
| `IN_ALL_OF` | 同时包含 | 字段值包含 value 中所有项才触发 |

### switch 字段

| rule | 中文 |
|---|---|
| `EQ` | 等于（传开关的 active/inactive 值，如 `"Y"` / `"N"`） |
| `NE` | 不等于 |

### 按控件类型的可用算子总表（核对 2026-10-28）

> 下表「通用」= `EQ` `NE` `EMPTY` `NOT_EMPTY` `VALUE_CHANGE`。

| 控件 | 可用算子 |
|---|---|
| 文本类（input/textarea/phone/email/auto-number/time 等，凡未被 `filterString` 排除者） | 通用 + `IN` `NOT_IN` `BEFORE` `NOT_BEFORE` `AFTER` `NOT_AFTER` |
| `number` `integer` `money` `slider` `rate` `summary`、formula[number] | 通用 + `GT` `GE` `LT` `LE` |
| `date`（`options.type` ∈ date/datetime/year/month/quarter/week）、formula[date] | 通用 + `DATE_LT` `DATE_LE` `DATE_GT` `DATE_GE` |
| `date`（`dates`/`daterange`/`datetimerange`）、formula[其他]、`area-linkage` | 仅通用 |
| `radio`、`oa-sign-holiday-select` | 通用 + `IS_ONE_OF` `NOT_IS_ONE_OF` |
| `select`（**不论单选多选**）、`checkbox` | 通用 + `IN_ONE_OF` `NOT_IN_ONE_OF` `IN_ALL_OF` |
| `select-user` `select-depart` `select-depart-post` `org-role` | 通用 + `multiple===false` → `IS_ONE_OF` `NOT_IS_ONE_OF`；`multiple===true` → `IN_ONE_OF` `NOT_IN_ONE_OF` `IN_ALL_OF`（`multiple` 缺省时两组都没有） |
| `select-tree` `table-dict` | 通用 + 文本算子（未被 `filterString` 排除）+ 单选 `IS_ONE_OF` 组 / 多选 `IN_ONE_OF` 组 |
| `link-record`（非子表） | 通用 + `showMode:"single"` → `IS_ONE_OF` 组；`"many"` → `IN_ONE_OF` 组 |
| `sub-table-design`、`isSubTable` 的 `link-record` | `EMPTY` `NOT_EMPTY` `VALUE_CHANGE` |
| `imgupload` `file-upload` `hand-sign` | `EMPTY` `NOT_EMPTY` `VALUE_CHANGE` |
| `switch` | `EQ` `NE` `VALUE_CHANGE` |

> **核对 2026-10-28 更正**：
> - 上文「通用规则（除 switch）」不准确：`VALUE_CHANGE` 没有 filter，**switch 也可用**；只有 `EMPTY/NOT_EMPTY` 排除 switch。
> - 上文「单选类」把单选 `select` 隐含归入 `IS_ONE_OF` 不对：`IS_ONE_OF` 只对 `radio`/`oa-sign-holiday-select` 无条件开放，**`select` 单选也只有 `IN_ONE_OF` 组**（`IN_ONE_OF.filter` 取 `chooseFieldTypes - ['radio']`）。
> - `EQ`/`NE` 并非只限文本/数值/switch：除子表与上传类外**所有字段都可用**。

---

## 动作项（actions 数组元素）

```json
{
  "type": "SHOW",
  "value": ["input_xxx", "select_yyy"]
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `type` | ✅ | 动作类型，见下表 |
| `value` | ✅ | 目标字段 model 数组；`MESSAGE` 类型传字符串；`LOCK` 传 `[]` |

### 动作类型（type）完整表

| type | 中文 | value 格式 | 说明 |
|---|---|---|---|
| `SHOW` | 显示 | `[model, ...]` | 可含普通字段、容器（grid/tabs）、静态组件（divider/text/buttons） |
| `HIDE` | 隐藏 | `[model, ...]` | 同上 |
| `EDIT` | 可编辑 | `[model, ...]` | 仅普通字段 |
| `READONLY` | 只读 | `[model, ...]` | 仅普通字段 |
| `REQUIRED` | 必填 | `[model, ...]` | 仅普通字段 |
| `SHOW_TAB_PANE` | 显示 Tab 页 | `["tabModel.paneName", ...]` | 格式：tabs 的 model + "." + pane 的 name |
| `HIDE_TAB_PANE` | 隐藏 Tab 页 | `["tabModel.paneName", ...]` | 同上 |
| `MESSAGE` | 提示错误 | `"错误提示文字"` | **value 是字符串，不是数组** |
| `LOCK` | 锁定记录 | `[]` | 禁止编辑整条记录 |
| `CLEAN_VALUE` | 清空值 | `[model, ...]` | 将指定字段的值清空为 null |

> **SHOW/HIDE 的特殊性**：这两个动作的 value 可以包含容器组件（grid/tabs）和静态无值组件（divider/text/buttons），其他动作只能选择有值的普通字段。

> **各动作的实际效果（核对 2026-10-28）**：
>
> | type | 实际改写 | 可选目标 | 条件不满足时 |
> |---|---|---|---|
> | `SHOW` / `HIDE` | `options.hidden = false / true` | 普通字段 + 容器（`card`/`tabs`/`grid`）+ 静态组件 | 还原 `hidden` 初始值 |
> | `EDIT` | `options.disabled = false, readonly = false` | 普通字段（含子表整体） | 还原 `disabled/readonly` 初始值 |
> | `READONLY` | `options.disabled = true, readonly = true` | 同上 | 同上 |
> | `REQUIRED` | 改 `rules[model]` 里的 `required`（无则追加 `{required:true, message:"请填写此项"}`）并同步 `options.required` | 同上 | 还原 `required` 初始值；变为非必填时 `clearValidate` |
> | `SHOW_TAB_PANE` / `HIDE_TAB_PANE` | 改 `tabs.panes[name=paneName].hidden` | **只能选 tabs 的页签**，value 形如 `"<tabsModel>.<pane.name>"` | 还原 pane 的 `hidden` |
> | `CLEAN_VALUE` | `models[model] = null` | 普通字段 | **无还原**（值不会回来） |
> | `MESSAGE` | handler 为空；由校验器在**条件字段**上报错，错误文字 = value（同规则多条 MESSAGE 以 `；` 合并），缺省为「校验失败」 | — | 校验通过 |
> | `LOCK` | handler 为空；仅编辑/查看态 mounted 时判断一次，命中则整表单只读 | value 恒为 `[]`（界面是禁用输入框） | — |
>
> 注意 `MESSAGE` 报错位置是**条件字段本身**（`rules[].model`），不是表单顶部，也不会挂到 `valueType:"field"` 的比较字段上。

> **反向动作**：系统会自动处理反向逻辑——当条件不满足时，`SHOW` 的反向是 `HIDE`，`EDIT` 的反向是 `READONLY`，`REQUIRED` 无反向（条件不满足时恢复为非必填）。
>
> **核对 2026-10-28 更正**：`reverseAction` 字段虽在 ActionTypeMap 中定义，但运行态「第二版反向操作」已注释掉，实际用的是「第三版还原初始状态」；`REQUIRED` 不满足时也是**恢复字段原始的 `required`**，原本必填的字段不会变成非必填。以下面的「回到字段原始状态」为准。
>
> **⚠️ 反向逻辑的本质是"回到字段原始状态"，而非"主动切换到相反状态"**。因此配置业务规则前，必须确认目标字段的原始属性与预期默认状态一致，否则规则不生效：
> - 用 `SHOW` 控制显示 → 字段 `options.hidden` 必须为 `true`（默认隐藏），否则条件不满足时字段依然可见
>   - ⚠️ **按需求文档建敲敲云应用时例外**：需求没写「默认隐藏」就**不要**替它补 `hidden=true`，字段保持可见（与线上一致；见 `app-spec.md`「需求原文的默认读法」第 4 条）。上面这条只适用于用户明确要「满足条件才显示」的场景
> - 用 `HIDE` 控制隐藏 → 字段 `options.hidden` 必须为 `false`（默认可见），否则条件不满足时字段依然隐藏
> - 用 `EDIT` 控制可编辑 → 字段原始应为 `readonly: true` 或 `disabled: true`
> - 用 `READONLY` 控制只读 → 字段原始应为 `readonly: false`
>
> **操作步骤**：配置业务规则前，先用 `query_form` 查询目标字段的当前原始属性，必要时先用 `update_widget(..., key=字段key)` 修正原始属性，再写入规则。

---

## 完整示例

### 示例 1：当状态为"审核中"时，隐藏"提交按钮"并显示只读提示

```json
{
  "name": "审核状态锁定",
  "enabled": true,
  "matchType": "AND",
  "rules": [
    {
      "model": "radio_1774607211242_100001",
      "rule": "IS_ONE_OF",
      "valueType": "fixed",
      "value": ["auditing"]
    }
  ],
  "actions": [
    {
      "type": "HIDE",
      "value": ["buttons_1774607211242_200001"]
    },
    {
      "type": "MESSAGE",
      "value": "当前记录正在审核中，无法修改"
    }
  ]
}
```

### 示例 2：当金额 > 10000 时，报销说明必填

```json
{
  "name": "大额报销必填",
  "enabled": true,
  "matchType": "AND",
  "rules": [
    {
      "model": "money_1774607211242_100002",
      "rule": "GT",
      "valueType": "fixed",
      "value": ["10000"]
    }
  ],
  "actions": [
    {
      "type": "REQUIRED",
      "value": ["textarea_1774607211242_200002"]
    }
  ]
}
```

### 示例 3：字段间比较 + 提交校验 + Tab 页显示（核对 2026-10-28）

```json
{
  "name": "金额超预算",
  "enabled": true,
  "matchType": "OR",
  "rules": [
    {"model": "money_a", "rule": "GT", "valueType": "field", "value": ["money_budget"], "valueText": "$money_budget$"},
    {"model": "textarea_reason", "rule": "EMPTY", "valueType": "fixed", "value": []}
  ],
  "actions": [
    {"type": "MESSAGE", "value": "金额超出预算或未填写说明"},
    {"type": "SHOW_TAB_PANE", "value": ["tabs_1.pane_2"]}
  ]
}
```

- `MESSAGE` 的报错分别挂在 `money_a`、`textarea_reason` 两个条件字段上（提交校验时触发，`money_budget` 上不报错）；`SHOW_TAB_PANE` 的 value 是 `tabs 的 model + "." + pane.name`。
- 该规则同时进入 `checkConfig` 和 `normalConfig` 两个分类。

---

## Python 操作

> **保存前自动校验：已支持（2026-10-28）**。`update_design_config` / `save_design_from_file` / `update_form` / `create_form`
> 保存前会调用 `scripts/design_validators.py` 的 `validate_biz_rules`：算子不在词表（如 `NE_FIELD`）、算子不适用于字段类型
> （复用 `query_rule_map.available_rules`）、`valueType` 不是 `fixed`/`field`、`field` 值带 `$`、条件/动作/比较字段 model 不存在、
> 引用子表列、Tab 动作不是 `tabsModel.paneName` 或页签不存在、动作类型非法、`MESSAGE` value 不是字符串 → **抛 ValueError 不保存**；
> 空条件/空动作/有值算子 value 为空 → 打印警告。线上原本就有的问题降级为警告。确认要强存：`skip_validate=True`。
> 写规则前可先离线自检：
> ```python
> from design_validators import validate_biz_rules
> errors, warnings = validate_biz_rules(design_json, new_rules)   # new_rules 缺省时取 design_json['config']['bizRuleConfig']
> ```

业务规则保存在 `config.bizRuleConfig` 中，使用 `update_design_config` 快捷函数更新：

```python
from desform_utils import init_api, update_design_config

init_api('<api_base>', '<token>')

# 新增一条规则
rules = [
    {
        "name": "状态锁定",
        "enabled": True,
        "matchType": "AND",
        "rules": [
            {
                "model": "radio_xxx",
                "rule": "IS_ONE_OF",
                "valueType": "fixed",
                "value": ["done"]
            }
        ],
        "actions": [
            {"type": "LOCK", "value": []}
        ]
    }
]
update_design_config('my_form_code', {"bizRuleConfig": rules})
```

> **注意**：`bizRuleConfig` 是数组，`update_design_config` 对数组采用**整体替换**策略。
> 如需追加规则，必须先查询现有规则再追加，不能只传新规则。

> ⛔ **整单保存会静默抹掉 `bizRuleConfig`**（2026-09-28 实测）。`save_design_from_file` /
> `update_form` 那条「读整份设计 JSON → 改 → 存回去」的路径**不保留业务规则**：你在构建中途
> 用整单保存打过任何补丁（改宽度、改默认值、关填报通知…），先前写好的规则就**没了**，
> 而接口返回 `success`、回读控件也都正常，只有打开表单才发现规则不生效。
> 用户报障形态：「上面有值，下面没有放开」——规则该放开的子表 / 区块一直是灰的。
> - **`update_widget` / `add_widget` 走单独接口，不影响业务规则**（同次实测：改完 hidden 回读规则仍在），
>   所以「改控件属性 → 再写规则」是安全顺序；反过来用整单保存就必须**在最后重写一遍规则**。
> - **每次整单保存后，都回读 `config.bizRuleConfig` 确认条数没归零**，别信 save 的返回值。
> - 排障口诀：规则疑似不生效，**先 `query_form` 数一下长度**——落点在
>   `json.loads(desformDesignJson)['config']['bizRuleConfig']`（`config` 层里同时还放
>   `titleField`，**存 model**）；`query_form` 返回行的顶层**没有**这两个键，别在顶层找。
>   长度 0 = 被整单保存抹了，与规则本身写没写对无关。
>
> ⚠️ **核对存疑（2026-10-28）**：前端设计器/表单设置页本身就是**整单保存**（`PUT /desform/edit` 提交整份 `desformDesignJson`，业务规则随 `config.bizRuleConfig` 一起落库），前端代码里没有任何保存时剔除 `bizRuleConfig` 的逻辑。因此「整单保存抹规则」不是接口/前端行为，更可能是脚本侧构造的设计 JSON 里 `config` 不含（或用旧快照覆盖了）`bizRuleConfig`。上面的实测现象与防御做法保留不变，但根因应到 `save_design_from_file` / `update_form` 的 JSON 来源中排查。
>
> ✅ **根因已定位并修复（2026-10-28 本地实测）**：`save_design_from_file`（export → save）**会保留**业务规则；真正抹规则的是 `update_form`——它按默认值重建整个 `config`（`bizRuleConfig: []`）。现 `update_form` 默认 `keep_config=True`，沿用线上业务规则及其它表单级设置。若是更早用旧版 `update_form` 打过补丁，规则需重写。「每次整单保存后回读 `bizRuleConfig` 条数」仍建议保留。

```python
from desform_utils import init_api, query_form, update_design_config
import json

init_api('<api_base>', '<token>')

# 查询现有规则
form_data = query_form('my_form_code')
design_json = json.loads(form_data['desformDesignJson'])
existing_rules = design_json['config'].get('bizRuleConfig', [])

# 追加新规则
new_rule = { ... }
existing_rules.append(new_rule)

update_design_config('my_form_code', {"bizRuleConfig": existing_rules})
```

> ⚠️ **第一个参数是表 code —— 写错表不报错**。手写补丁凭注释/记忆标 code 时，能把整条规则写到**别的表**上：
> 规则里的 `model` 引用的是原表字段，写到错表后原表无规则、错表上引用不存在的 model（静默失效），
> 而「按同一个错的 code 回读」自洽、三道闸门全绿（2026-10-08 实测：交付核对该表映射才暴露）。**表 code 一律按表名从映射解析**（如 `flows_ctx.json`），
> 写前断言 `rules[].model` / `actions[].value` 的字段都存在于目标表设计 JSON 里。
