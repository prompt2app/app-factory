# 发布设置（外部链接）

发布设置的本质是**外部链接配置**，所有字段均存储在 `designConfig.config` 中。
通过 `update_design_config` 修改，无需改动控件列表。

---

## config 字段说明

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `allowExternalLink` | boolean | `false` | 是否允许外部链接访问 |
| `externalTitle` | string | `""` | 页面标题（显示在浏览器标签页）；为空时输入框回显 `desformName`。`"#empty#"` 只是输入框清空时的**临时值**，失焦即还原为 `""` 再保存（核对 2026-10-28，见下文更正） |
| `dialogOptions.width` | number | `1000` | 页面宽度（px），最小 320，大屏显示器上表单区域宽度，移动端不受影响。**核对 2026-10-28**：与设计器右侧「表单属性 → 弹窗宽度」是**同一个键**，改这里会同时改弹窗宽度 |
| `headerImgUrl` | string | `""` | 页眉图片 URL（单个 URL 字符串，非数组；建议图片宽度 1600px） |
| `externalLinkShowData` | boolean | `false` | 保存后是否展示已保存的数据。**核对 2026-10-28**：新建表单默认 `false`，但**旧版 JSON 缺失该键时**前端升级逻辑补成 `true` |

---

## 外部链接 URL 格式

```
{BASE_URL}/desform/pub/{desformId}
```

- 使用的是表单 **ID**，不是 code
- `desformId` 从 `query_form(code)['id']` 获取
- `BASE_URL` 是后端地址（`init_api` 传入的第一个参数）

---

## externalTitle 的特殊值处理

前端对 `externalTitle` 有特殊处理：

| 场景 | 存储值 | 显示值 |
|------|--------|--------|
| 用户未填写（显示表单名） | `""` 或未设置 | 自动显示 `desformName` |
| 用户主动清空 | `"#empty#"` | 显示为空 |
| 用户填写内容 | `"我的表单"` | `"我的表单"` |

**AI 配置时**：直接传用户希望显示的标题字符串即可，不需要传 `"#empty#"`。若用户要求清空标题，传 `"#empty#"`。

> **更正（核对 2026-10-28）**： 的真实逻辑是——
> - getter：`externalTitle === '#empty#'` → 输入框显示 `''`；否则显示 `externalTitle || window.desformName`
> - setter：输入框被清空时临时写入 `'#empty#'`（防止 getter 立刻回填表单名）
> - **失焦 `onBlurExternalTitle`：若值为 `'#empty#'` 则改回 `''`，然后才保存**
>
> 所以通过 UI 操作**永远不会把 `#empty#` 存进库**，清空标题保存后等价于"未填写→显示表单名"。上表"用户主动清空 → 存储 `#empty#`"与 UI 行为不符。
> 通过 API 直接写入 `"#empty#"` 时，设置页输入框会显示为空；外链页面（后端渲染，不在本前端仓库）是否显示空标题**未核实**，不要承诺效果。
> - 2026-10-28 本地实测：`update_design_config(code, {"externalTitle":"#empty#"})` 回读值就是字面量 `"#empty#"`，后端不做转换。外链页显示效果仍未核实，**默认不要写 `#empty#`**，用户要求「不显示标题」时先说明这一点。

---

## Python 操作示例

```python
from desform_utils import init_api, query_form, update_design_config

init_api('<api_base>', '<token>')

# 开启外部链接（最简）
update_design_config('my_form', {"allowExternalLink": True})

# 完整配置
update_design_config('my_form', {
    "allowExternalLink": True,
    "externalTitle": "员工信息填报",
    "dialogOptions": {"width": 800},   # 只更新 width，不影响 top/padding
    "externalLinkShowData": True,
    "headerImgUrl": "https://example.com/banner.png",
})

# 关闭外部链接
update_design_config('my_form', {"allowExternalLink": False})

# 获取外部链接 URL
form_data = query_form('my_form')
api_base = '<api_base>'
external_url = f"{api_base}/desform/pub/{form_data['id']}"
print(f"外部链接：{external_url}")
```

---

## 注意事项

- `dialogOptions` 是嵌套对象，`update_design_config` 会深度合并，只传需要改的子字段即可
- `headerImgUrl` 是单个字符串，不是数组；前端组件内部会转换为数组格式展示，但 config 中存的始终是字符串
- 外部链接中**无法使用**用户、部门组件（前端有提示）

---

## 核对补充（核对 2026-10-28）

### 菜单显示条件

| 菜单 name | 文案 | ifShow |
|---|---|---|
| `release` | 发布设置 | 无条件显示 |
| `notice` | 填报通知 | 无条件显示 |
| `print` | 打印设置 | 无条件显示 |
| `functional-switch` | 功能开关 | 仅 `isLowApp` |
| `rules` | 业务规则 | 无条件（`ifShow` 已注释） |
| `custom-button` | 自定义按钮 | 仅 `isLowApp` |

`FormSettingBox` 的 `isLowApp` prop **默认 `true`**。发布/通知/打印三页在敲敲云与非 lowApp 下内容完全一致，组件内部没有任何 `isLowApp` 分支。

### UI 项 → 键名

| UI 文案 | 控件 | 键名 | 显示条件 |
|---|---|---|---|
| 允许外部链接访问 | el-switch，`@change` 即保存 | `allowExternalLink` | 始终 |
| （只读输入框）+「打开外部链接」「生成二维码」按钮 | — | 无（纯前端） | `allowExternalLink=true` |
| 页面标题 | el-input，失焦保存 | `externalTitle` | 同上 |
| 页面宽度（px） | el-input-number `min=320`，失焦保存 | `dialogOptions.width` | 同上 |
| 页眉图片 | JPictureUpload（`length:1`，单图），变更即保存 | `headerImgUrl`（取 `fileList[0].url`，无图时 `''`） | 同上 |
| 保存后显示数据 | el-switch，变更即保存 | `externalLinkShowData` | 同上 |

- 外链地址 = `$ls.get(BASE_URL) + '/desform/pub/' + window.desformId`。
- 二维码：前端 `QRCode` 库对上述完整 URL 生成，「下载」文件名为 `二维码（{desformName}）.png`。**没有任何后端接口**，AI 若需二维码只需给出 URL。
- 本页**不涉及外链授权（`/desform/url/*`）接口**，前端仓库中也没有任何调用。

### 保存链路（发布/通知/打印三页通用）

1. 任一项变更 → `onTrySave` → 150ms 防抖 → `$refs.form.validate` 通过才 `emit('save')`；底部「保存」按钮同样走校验。
2. `FormSettingBox.onSave` → `getSaveJson(designJson)`：会检查**重复字段 model**（有则报"存在字段问题，请先处理"并中止），以及**标题字段**（缺失会自动挑一个，挑不到则报"没有支持设为标题的字段"并中止）。
3. 宿主保存（demo 与集成模式一致）：`list` 为空时提示"无法保存空表单"；否则

```http
PUT /desform/edit        (timeout 60s)
{
  "id": "<desformId>",
  "desformDesignJson": "<JSON.stringify(designJson)>",
  "updateCount": 3,
  "refTableDefaultValDbSync": {},
  "autoNumberDesignConfig": { ... }
}
```

   成功后用 `res.result.updateCount` 覆盖本地版本号（乐观锁）。
4. `displayOnly=true` 时整页表单与保存按钮禁用。

### 非 lowApp 设计器里的重复入口

设计器右侧「表单属性」（标注 `TODO 待删`，仅 `!isLowApp` 显示）也有「启用外部链接 / 保存后显示数据 / 打开外部链接 / 生成二维码」，但它拼的地址是 **`/desform/ext/{desformCode}`**，与发布设置页的 `/desform/pub/{desformId}` 不同。两者写的是同一组 config 键。

### 最小示例

```json
{"allowExternalLink": true, "externalTitle": "员工信息填报",
 "dialogOptions": {"width": 800}, "headerImgUrl": "", "externalLinkShowData": false}
```
