# 应用角色权限（应用 → 用户 → 角色权限 / 用户）

> 敲敲云每个应用自带的「角色」体系：决定谁能进这个应用、能看/改/删哪些工作表/视图/记录/字段、能用哪些操作。
> **与系统角色（`/sys/role/*`、`/desform/auth/*` 字段权限）不是一回事**——系统角色只能作为本页「成员」被拉进应用角色。
>
> 一条命令：`scripts/lowapp_role_auth.py`。**禁止为此现写临时 .py、禁止手拼 `formAuthList`。**
> 所有名称（角色、工作表、视图、字段、按钮、用户、部门、系统角色、职位、权限中文）都由脚本按**当前租户 + 当前应用**现查解析；
> 查不到 / 重名直接报错并列出候选。**不要从会话记忆或别的应用里抄 id / code / 视图名。**

```bash
python "<skill目录>/scripts/lowapp_role_auth.py" --api-base <地址> --token <token> --tenant-id <租户ID> --app-id <应用ID> --json '{"action":"list"}'
python "<skill目录>/scripts/lowapp_role_auth.py" ... --config <utf8.json>     # 含中文时用 --config（Windows）
```

## action 一览

| 意图 | JSON |
|---|---|
| 角色列表（含成员数） | `{"action":"list"}` |
| 看某角色权限（可读摘要） | `{"action":"get","role":"成员"}`；加 `"raw":true` 返回接口原文 |
| 新建角色·简单模式 | `{"action":"create","name":"销售","scope":"可查看所有记录，但只能编辑、删除自己拥有的记录","ops":["新增","导出"]}` |
| 新建角色·高级模式 | `{"action":"create","name":"仓管","mode":"super","forms":[…]}`（见下） |
| 改角色 | `{"action":"update","role":"销售", …要改的项}`——**未给的项保持现状**（简单：scope/ops/subordinate；高级：未列出的应用项原样保留；列出的应用项里没写的 `create/read/update/delete`、`record`、`ops`、`fields` 以及没点名的字段也沿用现状——只改一个字段时只传 `fields` 即可） |
| 预演不提交 | 任意 create/update 加 `"dryRun":true`，打印将提交的请求体 |
| 复制角色 | `{"action":"copy","role":"成员","name":"成员2"}`（name 缺省 = 原名 + `-复制`） |
| 删除角色 | `{"action":"delete","role":"销售"}`（先向用户确认；管理员角色拒删） |
| 成员列表 | `{"action":"members"}` 或加 `"role":"成员"` |
| 加成员 | `{"action":"add_members","role":"成员","users":["zhangsan","李四"],"departs":["研发部"],"roles":["系统角色名或roleCode"],"positions":["总监"]}` |
| 移出成员 | `{"action":"remove_members","role":"成员","users":["李四"]}`；**不给 role = 移出整个应用**（UI「全部用户」页的移出） |
| 改成员所属角色 | `{"action":"set_member_roles","users":["李四"],"toRoles":["只读","销售"]}`（可多角色） |

- `role` 可写角色名或 id。`users` 按 username 精确匹配，其次 realname；部门按名称；系统角色按名称或 roleCode；职位按名称或 code。都可直接写 id。
- 加进**管理员**角色 = 授予应用全部权限，脚本要求显式 `"confirmAdmin": true`。应用所有者（`isOwner`）不能移出。

## 两种模式

### 简单模式（UI「分发所有应用项（简单）」，`authMode:"easy"`）
对应用内全部应用项一刀切。

- `scope`（「权限」下拉，字典 `easyAuthRecord`，写中文或 key 均可）：
  `read_all_update_all` 可查看、编辑、删除所有记录 / `read_all_update_myself` 可查看所有记录，但只能编辑、删除自己拥有的记录 /
  `read_join_update_myself` 可查看加入的，只能编辑、删除自己拥有的记录 / `readonly` 对所有记录只有查看权限
- `ops`（「操作权限」，字典 `easyAuthOperation`）：新增 `add`、分享 `share`、导入 `import`、导出 `export`、讨论 `comment`、系统打印 `print`、附件下载 `download`、日志 `log`；写 `"all"` 全选、`[]` 全不选。
  `scope=readonly` 时脚本自动去掉「新增」（与前端一致）。
- `subordinate`：是否含下属数据，默认 0。

### 高级模式（UI「分发有选择的应用项（高级）」，`mode:"super"`）
`forms` 每项对应一个应用项（工作表 / 仪表盘），`form` 写菜单名或表 code：

```json
{"form":"订单", "create":true, "read":true, "update":true, "delete":false,
 "views":{"全部":{"read":1,"update":1,"delete":0}, "我的订单":{"read":1}},
 "record":{"read":"全部","update":"用户拥有的","delete":"用户拥有的","subordinate":false},
 "ops":{"table":["导出","批量操作"],"record":["系统打印"],"button":["自定义按钮名"]},
 "fields":{"金额":{"create":1,"read":1,"update":0}}}
```

- **查看/编辑/删除挂在视图上**，表级是视图的汇总（任一视图勾了，表级即为 1）；`create` 只在表级。
  不写 `views` = 表级 read/update/delete 套到该表**全部视图**；写了 `views` = **只开列出的视图**，其余视图关闭。勾编辑/删除会自动带上查看（前端联动）。
- 仪表盘（`drag`）只有 `read`。
- `record` 记录范围：查看 `全部(all)` / `用户加入的(join)`；编辑、删除 `全部(all)` / `用户拥有的(own)`。只对已开启的权限生效。
- `ops`：`table` 表级（字典 `superAuthOptTable`：导入/导出/批量操作；分享/讨论/日志前端暂时屏蔽，不提交）、`record` 记录级（`superAuthOptRecord`：分享/讨论/系统打印/附件下载/日志）、`button` 该表自定义按钮（按 label）。某组不写 = 全选，`[]` = 全不选。
- `fields`：列出的字段按给定值（只写的那几列生效，如 `{"附件":{"read":0}}` 只关查看）；**未列出的字段 create 时默认开、update 时沿用现状**（被禁用的权限列除外，如没开新增则字段新增恒 0）。
  > 2026-10-29 修：此前 update 只传某表 `fields` 时，没写的表级开关被当成 0 → 该表全部字段清 0、记录范围清空；未列出字段也被重置为全开。
- **`record` / `ops` / `fields` 不写 = 不提交该表的这类配置**（update 时保留原值）。UI 里没打开过「设置」抽屉的表也是这样，库里没有记录，抽屉打开时前端显示「默认全选」——这是显示默认值，不代表库里有配置。

## 接口契约（脚本已封装，排障时看）

基础路径 `/online/lowAppAuth`，请求头需 `X-Tenant-Id` + `x-low-app-id`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `roleList?appId=&column=orderNum&order=asc&countFlag=1` | 角色列表，`count`=成员数 |
| GET / POST / PUT | `authRoleInfo` | 详情（`?id=`）/ 新建 / 保存（body 带 `id`）；POST 返回新 id |
| DELETE | `authRoleInfo?id=` | 删除角色 |
| POST | `copyAuthRole` | `{id, name}` |
| GET | `authRoleUserList?appId=[&authRoleId=&type=&relationName=]` | 成员（`relationId` = 用户/部门/系统角色/职位 id，`type` = `sys_user/sys_depart/sys_role/sys_position`） |
| POST | `authRoleUser` | `{appId, authRoleId, relationIdList, type}` |
| DELETE | `authRoleUser`（JSON body） | `{appId, relationIdList[, authRoleId]}`；不带 authRoleId = 移出应用 |
| PUT | `authRoleUser` | `{appId, authRoleId(原), authRoleIdList(新), relationUserList:[{id,type}]}` |

保存体：`{name, description, authMode, appId, orderNum, recordAuthList, operationAuthList[, formAuthList, fieldAuthList]}`。
- 简单：`recordAuthList=[{scopeKey, subordinate}]`，`operationAuthList` 只放勾选项 `{opKey, opType:"easy", opStatus:1}`。
- 高级：`formAuthList` 覆盖**应用内全部**应用项（表级一行 `authType=form|drag`，每视图一行 `authType=view` + `viewId`）；
  其余三组按 `designFormCode` 区分（`recordAuthList` 带 `scopeType=read|update|delete`；`operationAuthList` 每组列全部选项、`opStatus` 0/1）。
- PUT 是**整角色覆盖**：漏掉的表/视图即被清空。所以脚本先读现状再合并，不要手拼局部体提交。
- `authRoleInfo` 详情不回 `orderNum`，保存时脚本从 `roleList` 补，避免排序丢失。

> 2026-10-28 实测：10 个 action 全部对真实接口跑通（简单↔高级切换、增量 update 保留未列出项、copy、成员按职位加入/换角色/移出角色/移出应用、
> 删除与三条保护），无改动 update 的 dryRun 与线上数据逐条一致。

## 易错点

- **角色 `code` 不代表权限**：新应用自带 `admin` 管理员 / `element` 成员 / `readonly` 只读；改名、改模式后 code 不变（一个叫「只读」的 code 可能早已是有增删改权限的高级角色）。判断权限一律看 `get` 摘要。
- 管理员角色（`code=admin`）无权限配置，`get` 只给提示，`update`/`delete` 拒绝。
- 页面右上角「发送通知？」「允许查看？」两个勾选框在前端未绑定任何数据，无接口可配。
- 验收：create/update 后脚本自动回读 `get` 摘要输出，对照需求逐表核对；`dryRun` 可在提交前看完整请求体。
