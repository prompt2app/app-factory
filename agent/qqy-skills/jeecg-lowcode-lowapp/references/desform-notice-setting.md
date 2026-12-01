# 填报通知

当表单有新的填写记录时自动通知指定人员。所有字段均存储在 `designConfig.config` 中，通过 `update_design_config` 修改。

---

## config 字段说明

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enableNotice` | boolean | `false` | 是否启用通知 |
| `noticeMode` | string | `"external"` | 通知触发模式，见下方枚举 |
| `noticeType` | string | `"system"` | 通知方式，**逗号分隔的多选值**，见下方枚举 |
| `noticeReceiver` | string | `""` | 通知接收人，**逗号分隔的 username（sysUserCode）** |

---

## noticeMode 枚举值

| 值 | 含义 |
|----|------|
| `"external"` | 仅外部链接通知（通过外部链接填报时才发通知） |
| `"always"` | 总是通知（任何途径填报均发通知） |

---

## noticeType 枚举值（多选，逗号拼接）

| 值 | 含义 |
|----|------|
| `"system"` | 系统通知（站内通知） |
| `"email"` | 邮件 |
| `"wechat_enterprise"` | 企业微信 |
| `"dingtalk"` | 钉钉 |

多种通知方式同时使用时，逗号拼接：`"system,email"`

---

## 校验规则

`enableNotice=true` 时，以下两个字段**均必填**：
- `noticeType`：不能为空字符串
- `noticeReceiver`：不能为空字符串

前端启用通知时若 `noticeReceiver` 为空，会自动填入当前登录人的 `sysUserCode`。
**AI 配置时需主动传入接收人**，不依赖这个前端默认行为。

---

## noticeReceiver 格式

存储的是**逗号分隔的 username（即 sysUserCode）**，不是用户 ID 也不是用户名称。

```python
# 单人
"admin"

# 多人
"admin,zhangsan,lisi"
```

如何获取用户的 sysUserCode：通过 `jeecg-system` 技能查询用户列表，或让用户提供。

---

## Python 操作示例

```python
from desform_utils import init_api, update_design_config

init_api('<api_base>', '<token>')

# 开启通知（系统通知 + 邮件，仅外部链接时触发）
update_design_config('my_form', {
    "enableNotice": True,
    "noticeMode": "external",
    "noticeType": "system,email",
    "noticeReceiver": "admin",
})

# 总是通知，多人接收，多种方式
update_design_config('my_form', {
    "enableNotice": True,
    "noticeMode": "always",
    "noticeType": "system,dingtalk",
    "noticeReceiver": "zhangsan,lisi,wangwu",
})

# 关闭通知
update_design_config('my_form', {"enableNotice": False})
```

---

## 核对补充（核对 2026-10-28）

出处：；默认值、`util/。

### UI 项 → 键名

| UI 文案 | 控件 | 键名 | 显示条件 | 保存时机 |
|---|---|---|---|---|
| 启用通知 | el-switch | `enableNotice` | 始终 | `@change` |
| 通知模式 | JRadioGroup：`仅外部链接通知`(external) / `总是通知`(always) | `noticeMode` | `enableNotice=true` | `@input` |
| 通知方式 | JCheckboxGroup：`系统通知`(system) / `邮件`(email) / `企业微信`(wechat_enterprise) / `钉钉`(dingtalk) | `noticeType` | 同上 | `@change`，数组 `join(',')`，全不选存 `''` |
| 通知接收人 | JSelectUsers，`multiple:true`，`customReturnField:'username'` | `noticeReceiver` | 同上 | `@input` |

- 菜单无条件显示，本页无 `isLowApp` 分支，敲敲云/非 lowApp 一致。
- 默认值说明：config 层默认 `noticeType="system"`；通知方式控件自身声明的 `defaultValue:'email'`**不生效**（值由 `designConfig.noticeType` 决定），以 `system` 为准。
- 旧版 JSON 缺失这些键时，前端升级逻辑补默认值：`enableNotice=false / noticeReceiver='' / noticeMode='external' / noticeType='system'`。

### 校验

| prop | 规则 | 提示文案 |
|---|---|---|
| `noticeType` | `required: enableNotice` | 必须选择一种通知方式 |
| `noticeReceiver` | `required: enableNotice` | 请选择通知接收人 |

每次自动保存都会先跑这组校验，不通过则**静默不保存**。`enableNotice=false` 时两项均不校验。

> **scripts 侧同款校验：已支持（2026-10-28）**。`update_design_config` 等整单保存前调用 `design_validators.validate_form_config`：
> `enableNotice=true` 且 `noticeType` 或 `noticeReceiver` 为空 → 抛 ValueError 不保存（前端会自动填当前登录人，脚本不会，**必须显式传 `noticeReceiver`**）；
> 未知通知方式 / `noticeMode` 非 `external`/`always` → 警告。
> ```python
> update_design_config('my_form', {"enableNotice": True, "noticeMode": "always",
>                                  "noticeType": "system", "noticeReceiver": "admin"})
> ```

### 接收人自动填充

`watch designConfig.enableNotice (immediate)`：为 `true` 且 `noticeReceiver` 为空时，写入当前登录人 `userInfo.sysUserCode`；登录人信息来自 `GET /sys/user/getUserSectionInfoByToken`。

### 保存

与发布设置共用保存链路：整份 designJson 走 `PUT /desform/edit`（见 `desform-release-setting.md`「保存链路」）。本页没有独立接口；实际发通知由后端在数据提交时处理（前端仓库内未见相关调用）。

### 最小 config 片段

```json
{"enableNotice": true, "noticeMode": "always",
 "noticeType": "system,dingtalk", "noticeReceiver": "admin,zhangsan"}
```
