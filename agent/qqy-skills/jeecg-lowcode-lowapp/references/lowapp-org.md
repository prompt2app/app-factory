# 组织（租户）：加入 / 创建 / 注销 / 审批 / 成员与部门 / 组织角色 / 管理员

> 对应敲敲云应用首页左上角组织下拉里的「加入/创建组织」，以及组织管理页（`/myapps/settings/organization/<组织id>`）的
> 「组织信息」（改名称 / 行业 / 所在地 / 工作地点 / LOGO、职位、注销）「人员与部门」（添加 / 邀请成员、部门、审核）「组织角色」「管理员」「应用管理」「第三方配置」。
> 这是**当前登录账号**视角的操作，与「系统管理 → 租户管理」无关，不要混用那边的接口。
>
> 一条命令：`scripts/lowapp_org.py`。**禁止现写临时 .py。** 组织名、门牌号、申请人都由脚本现查解析；
> 查不到 / 重名直接报错并列出候选。**不要从会话记忆里抄组织 id 或门牌号。**

```bash
python "<skill目录>/scripts/lowapp_org.py" --api-base <地址> --token <token> --json '{"action":"list"}'
python "<skill目录>/scripts/lowapp_org.py" --api-base <地址> --token <token> --config <utf8.json>   # 含中文时用 --config（Windows）
```

不需要 `--tenant-id`：账号级操作脚本自己发 `X-Tenant-Id: 0`，针对某个组织的操作用 JSON 里的 `org`。

## action 一览

| 意图 | JSON |
|---|---|
| 当前账号所在的组织 | `{"action":"list"}` |
| 查组织门牌号 | `{"action":"info","org":"组织名或id"}` → `houseNumber` |
| 创建组织 | `{"action":"create","name":"组织名","trade":"制造业","companySize":"21-99人","position":"总监/主管/经理","department":"技术/IT/研发"}`（可选 `"viaOrg"`：用哪个自建组织的会员额度，见下「创建组织」） |
| 用门牌号申请加入 | `{"action":"join","houseNumber":"门牌号"}` |
| 查收到的组织邀请（待接受） | `{"action":"invites"}` |
| 接受 / 拒绝邀请 | `{"action":"accept_invite","org":"组织名或id"}`；拒绝用 `refuse_invite`（见下「接受邀请」） |
| 查待审的加入申请 | `{"action":"pending","org":"组织名"}` |
| 注销组织 | `--password <用户给的登录密码>` + `{"action":"cancel","org":"组织名"}`（见下「注销组织」） |
| 组织角色列表（含成员数） | `{"action":"role_list","org":"组织名"}` |
| 建组织角色 | `{"action":"role_create","org":"组织名","name":"角色名","description":"可选"}` |
| 改组织角色名 / 描述 | `{"action":"role_update","org":"组织名","role":"角色名/id/roleCode","name":"新名","description":"新描述"}` |
| 删组织角色 | `{"action":"role_delete","org":"组织名","role":"角色名"}`（有成员时拒绝，先移出成员） |
| 角色成员 | `{"action":"role_members","org":"组织名","role":"角色名"}` |
| 给角色加 / 移成员 | `{"action":"role_add_members","org":"组织名","role":"角色名","users":["username/姓名/手机号/userId"]}`；移出用 `role_remove_members` |
| 改组织信息 | `{"action":"update","org":"组织名","name":"新名","trade":"教育","companyAddress":"110105","workPlace":"文本","logo":"本地图片路径"}`（只写要改的项；`trade`/`companyAddress`/`workPlace`/`logo` 写 `""` 即清空） |
| 看集成配置（脱敏） | `{"action":"third_get","org":"组织名","type":"钉钉/企业微信/飞书"}` |
| 录入 / 修改集成 | `--secret <AppSecret>` + `{"action":"third_save","org":"组织名","type":"钉钉","corpId":"…","agentId":"…","appKey":"…","enabled":true}`（修改时只写要改的项；不换密钥可不带 `--secret`） |
| 取消绑定 | `{"action":"third_unbind","org":"组织名","type":"钉钉"}` |
| 同步通讯录到本地 | `{"action":"third_sync","org":"组织名","type":"钉钉/飞书"}` |
| 组织下全部应用 | `{"action":"app_list","org":"组织名","keyword":"可选","status":"开启/关闭(可选)"}` |
| 开启 / 关闭应用 | `{"action":"app_close","org":"组织名","app":"应用名或id"}`；开启用 `app_open` |
| 把自己设为应用管理员 | `{"action":"app_manage","org":"组织名","app":"应用名"}`（界面「管理应用」） |
| 转交应用 | `{"action":"app_transfer","org":"组织名","app":"应用名","owner":"新拥有者"}` |
| 职位列表 | `{"action":"position_list","org":"组织名"}` |
| 建 / 改名 / 删职位 | `position_create` `{"name"}`；`position_update` `{"position","name"}`；`position_delete` `{"position"}`（有成员拒绝，确认后加 `"force":true`） |
| 职位成员 | `position_members` / `position_add_members` / `position_remove_members`：`{"org","position","users":[…]}` |
| 组织成员 | `{"action":"member_list","org":"组织名"}` |
| 添加成员（新建账号） | `--password <用户给的初始密码>` + `{"action":"member_add","org":"组织名","realname":"张三","phone":"手机号","departs":["研发部"]}`（或用 `email` 作账号） |
| 邀请成员（已注册用户） | `{"action":"member_invite","org":"组织名","phone":"手机号","departs":["研发部"]}`（最多一个部门） |
| 把成员分到部门 | `{"action":"member_set_departs","org":"组织名","users":["张三"],"departs":["研发部","研发部/前端组"]}`（覆盖原部门） |
| 删除成员 | `--password <组织创建人登录密码>` + `{"action":"member_delete","org":"组织名","users":["张三"]}` |
| 部门树 | `{"action":"depart_list","org":"组织名"}` → 每项 `path`（如 `研发部/前端组`） |
| 建部门 / 子部门 | `{"action":"depart_create","org":"组织名","name":"前端组","parent":"研发部"}`（不写 parent = 顶级） |
| 改部门名 / 负责人 | `{"action":"depart_update","org":"组织名","depart":"研发部","name":"新名","chargePersons":["张三"]}`（`chargePersons:[]` 取消负责人） |
| 删部门 | `{"action":"depart_delete","org":"组织名","depart":"研发部/前端组"}` |
| 查三类管理员 | `{"action":"admin_list","org":"组织名"}` |
| 添加 / 移除管理员 | `{"action":"admin_add","org":"组织名","type":"组织应用管理员","users":["username/姓名/手机号/userId"]}`；移除用 `admin_remove` |
| 通过 / 拒绝申请 | `{"action":"approve","org":"组织名","users":["username/姓名/手机号/userId"]}`；拒绝把 action 换成 `reject` |

### 创建组织
- 只有 `name` 必填。当前账号自动成为该组织管理员。
- **「组织创建已达上限」先别信**：后端按请求头 `X-Tenant-Id` 判会员额度（`PayInterceptor`：头所指的组织须是**本账号自建且开了会员**，否则按默认额度）。
  脚本先用头 `0` 提交，报上限后**自动依次换本账号自建的各组织当请求头重试**；要指定用哪个组织的会员额度写 `"viaOrg":"组织名"`。
  全部试过仍报上限才是真到顶（报错里列出试过的请求头）。2026-10-29 实测：xshou 头 `0` 报上限、头 `1018` 建成北辰科技。
- 四个下拉写中文或序号（从 1 起）均可，脚本转成前端提交的值：
  - `trade` 行业：信息传输、软件和信息技术服务业 / 制造业 / 租赁和商务服务业 / 教育 / 金融业 / 建筑业 / 科学研究和技术服务业 / 批发和零售业 / 住宿和餐饮业 / 电子商务 / 线下零售与服务业 / 文化、体育和娱乐业 / 房地产业 / 交通运输、仓储和邮政业 / 卫生和社会工作 / 公共管理、社会保障和社会组织 / 电力、热力、燃气及水生产和供应业 / 水利、环境和公共设施管理业 / 居民服务、修理和其他服务业 / 政府机构 / 农、林、牧、渔业 / 采矿业 / 国际组织 / 其他
  - `companySize` 规模：20人以下 / 21-99人 / 100-499人 / 500-999人 / 1000-9999人 / 10000人以上
  - `position` 您的职级：总裁/总经理/CEO / 副总裁/副总经理/VP / 总监/主管/经理 / 员工/专员/执行 / 其他
  - `department` 您的部门：总经办 / 技术/IT/研发 / 产品/设计 / 销售/市场/运营 / 人事/财务/行政 / 资源/仓储/采购 / 其他
- 当前账号已在同名组织里时脚本拒绝，确需同名加 `"allowDuplicate": true`。
- 报「组织创建已达上限，请升级会员！」= 该账号的会员等级不允许再建组织，脚本绕不过。不要换接口硬建，
  让用户选：升级会员、换一个账号的 token 来建、或在界面注销不用的组织后再试。
- 建之前先跟用户确认名称：建错了只能注销，注销要登录密码。
- 建完脚本回读组织列表，返回新组织 id 和门牌号；后续建应用时把这个 id 当 `--tenant-id` 用。

### 加入组织
- 发起申请的是 **token 对应的账号**。要替别人加入，得用那个人的 token。
- 门牌号向目标组织的管理员要（管理员可用 `info` 查）。
- 提交后状态是「审核中」，**不算已加入**。要等目标组织的管理员 `approve`。

### 接受邀请（被别的组织邀请进来）
- 前端「我的组织」页 `MyVipTenant.vue`（2026-10-29 对照源码）：`getTenantListByUserId({userTenantStatus:'1,3,5'})`，
  `userTenantStatus==='5'` = 待接受的邀请，行内「加入」→ `status='1'`，「拒绝」→ `status='4'`；
  调 `PUT /sys/tenant/agreeOrRefuseJoinTenant`，参数 `tenantId`（数字）+ `status` 拼在 URL（`joinParamsToUrl`），**需 X-Sign**。
- `status` 只认 `'1'`/`'4'`，写 `agree` 报「类型不匹配，禁止修改数据」；不签名报「Sign签名校验失败」。脚本已处理。
- 用被邀请账号自己的 token 执行；接受后组织出现在 `list` 里，`userTenantStatus` 变 `1`。邀请的发起见 `member_invite`。

### 审批申请
- 用目标组织管理员的 token 执行。`pending` 列出该组织的申请（审核中 / 已拒绝）。
- `approve` 通过，`reject` 拒绝；已拒绝的也可以再 `approve`（对应界面的「重新审核」）。
- 执行完脚本回读 `pendingNow`：通过的人从列表里消失，拒绝的人状态变成「已拒绝」。

### 注销组织
- **必须有当前账号的登录密码**（接口强制，token 代替不了）。用户没给密码 → **停下来问用户要**，不要猜、不要从会话记录或别处翻找、不要改走别的接口。
- 密码只通过命令行 `--password` 传，**不要写进 JSON / config 文件 / 任何临时文件**，也不要在回复里复述密码。
- 注销不可恢复：组织下的应用、数据、成员关系一起没了。动手前先向用户确认组织名，并用 `info` + 应用列表
  （`lowapp_creator.py --tenant-id <组织id> --json '{"action":"list"}'`）告诉用户里面有什么、还有哪些成员会受影响。
- 执行后脚本回读组织列表，确认该组织已不在。
- **注销不一定能腾出「创建组织」名额**（2026-10-28 实测：注销一个自建组织后重建，仍报「组织创建已达上限」）。
  上限规则前端不可见。遇到上限**不要为腾名额去注销组织**，除非用户明确点名要注销哪个、并知道可能仍建不成。

### 组织角色
- 组织管理 → 组织角色页里的角色。它属于组织，不属于某个应用；应用里的「角色权限」见 `lowapp-role-auth.md`。
  组织角色可以被拉进应用角色当成员（`lowapp_role_auth.py add_members` 的 `roles`），也可以当简流审批人。
- `roleCode` 留空由后端随机生成（与界面一致），不要自己编。改名时 `roleCode` 不变。
- 同一组织里角色名不能重复（脚本查重）。
- 加成员只能加**该组织里的用户**；用户不在组织里先走 `join` + `approve`。
- 删除有成员的角色会被拒绝（界面也是「已存在用户，无法删除」）。

### 组织信息
- 界面每项单独保存，脚本也逐项提交，提交后回读逐项比对。
- `trade`（所在行业）用系统字典 `trade`，写中文或字典值；它和**创建组织**表单里写死的行业列表是两套，不要混用。
- `companyAddress`（所在地）存 **6 位行政区划代码**（区县级，如 `110105`）。地区名 → 代码的对照数据只在前端组件里，后端没有接口，所以脚本不解析中文地名；用户给的是地名时，先确认对应的区县代码再写。
- `workPlace` 是自由文本。
- `logo` 写本地图片路径：脚本先上传（`biz=logo`），再把返回的地址存进 `companyLogo`。
- 组织门牌号、组织编号不能改。

### 第三方配置（钉钉 / 企业微信 / 飞书）
- 必填项：钉钉 = corpId + agentId + AppKey + AppSecret；企业微信 = agentId + AppKey + AppSecret；飞书 = AppKey + AppSecret（没有 agentId）。
  缺哪项脚本报哪项，**问用户要，不要猜**。
- **AppSecret 只走 `--secret`**，不写进 JSON / 文件，不在回复里复述。读配置接口返回的是**明文密钥**，脚本输出一律脱敏（只露后 4 位）；不要自己去调接口把明文打出来。
- 修改时脚本先读现有配置再合并，没给的项（包括密钥）保持原值。
- **取消绑定**、**同步**都会影响真实组织：取消后对接中断；同步会把钉钉 / 飞书的部门和用户拉到本地（新增部门、用户）。动手前先跟用户确认。
- 企业微信的同步要在界面里逐个把企业微信用户对应到本地用户，脚本不支持，请用户在界面操作。
- 同步结果里 `successInfo` / `failInfo` 原样返回给用户。

### 应用管理
- 组织管理 → 应用管理页。删除应用用 `lowapp_creator.py` 的 `delete`，这里不重复实现。
- **关闭应用**：所有人不能再使用和查看，应用下的工作流全部停用。动手前先跟用户确认。
- **重新开启**后，工作流**不会**自动恢复，要在应用里手动开启（必要时用 miniflow skill）。
- `app_manage` 把**当前账号**加进该应用的管理员角色；已经是管理员时后端报「您已经是该应用的管理员角色」，属正常。
- `app_transfer` 的新拥有者必须已在组织里。
- 页面上「自定义图标」「只允许应用管理员创建应用」前端未开发 / 禁用，没有接口，不要找替代接口去实现。

### 职位
- 组织信息页「职位 → 设置」里的职位，属于该组织。职位 `code` 由后端生成。
- 加进职位的人必须已在组织里。职位可以作为应用角色成员（`lowapp_role_auth.py add_members` 的 `positions`）。

### 成员与部门
- **添加成员 = 新建一个系统账号**（手机号或邮箱作登录账号），并加入该组织。初始密码必须由用户给（8-20 位，含字母和数字），
  缺了就**问用户**；只走 `--password`，不写进文件，不在回复里复述。账号已存在时用**邀请**，不要重复建。
- **邀请成员**：按手机号邀请已注册的用户，可带一个部门。
- 部门写名称或完整路径（`研发部/前端组`），重名时必须写路径。
- `member_set_departs` 是界面「批量编辑 → 部门」，**覆盖**成员的部门；只改部门这一项，不会动用户其它资料。
  后端把空值当「不修改」，**清不掉部门**——脚本拒绝 `departs:[]`，要移出就改分到别的部门。
  **不要**用 `PUT /sys/user/edit` / `editTenantUser` 整条回写用户来改部门（会清空用户的组织关联，见 `desform-lowapp.md`「角色成员 / 用户租户关系」节）。
- 部门负责人只能从**该部门现有成员**里选（界面下拉同源），存的是用户 id。先 `member_set_departs` 把人分进部门，再 `depart_update` 设负责人。
  简流「部门负责人审批」取的就是这里，没设负责人任务会无人可收。
- 删除成员：界面只对「组织创建人 + 当天新建的成员」开放，并要创建人登录密码；其它情况以后端报错为准。离职交接不在本脚本范围。

### 管理员
- 组织管理 → 管理员页的三类管理员，`type` 写名称或 code：`超级管理员`(superAdmin) / `组织账户管理员`(accountAdmin) / `组织应用管理员`(appAdmin)。
  只写「管理员」会报错（不猜是哪一类）。
- 加的人必须已在该组织里。已经是该类管理员的人跳过。
- 组织创建人不能移出超级管理员（界面也不给删除按钮）。
- 移除 token 账号自己会失去该权限，脚本要求显式 `"confirmSelf": true`。
- 一般要超级管理员才能增删管理员；权限不够时以后端报错为准。

## 接口契约（脚本已封装，排障时看）

| 方法 | 路径 | 请求头 `X-Tenant-Id` | 参数 |
|---|---|---|---|
| GET | `/sys/tenant/getCurrentUserTenant` | `0` | 无；返回 `result.list[]`（`id`、`name`） |
| GET | `/sys/tenant/queryTenantAuthInfo?id=` | 该组织 id | 返回 `result.sysTenant`，其中有 `houseNumber` |
| POST | `/sys/tenant/saveTenantJoinUser` | `0` | `{name, trade, companySize, position, department, status:"1"}` |
| GET | `/sys/tenant/getTenantListByUserId?userTenantStatus=5` | `0` | 待接受的邀请（1 正常 / 3 审核中 / 4 已拒绝 / 5 受邀） |
| PUT | `/sys/tenant/agreeOrRefuseJoinTenant?tenantId=&status=1\|4` | `0` | 接受(1)/拒绝(4)邀请；**需签名** |
| POST | `/sys/tenant/joinTenantByHouseNumber` | `0` | `{houseNumber}` |
| GET | `/sys/tenant/getUserTenantPageList` | 该组织 id | `userTenantStatus=3,4&type=createBy`；`status` 为 3 审核中、4 已拒绝 |
| PUT | `/sys/tenant/agreeOrRejectUserJoin?userId=&status=` | 该组织 id | 参数在 URL 上；`status` 1 通过、4 拒绝 |
| PUT | `/sys/tenant/cancelTenant?id=&loginPassword=` | 该组织 id | 必须带 JSON 体 `{id}`，密码在 URL 上；注销组织 |
| GET | `/sys/role/listByTenant?tenantId=` | 该组织 id | 组织角色列表 |
| POST | `/sys/role/add` / `/sys/role/edit` | 该组织 id | `{id, roleName, description, tenantId, roleCode}`；新增时 `id`、`roleCode` 传空串 |
| DELETE | `/sys/role/delete?id=` | 该组织 id | 删除角色 |
| GET | `/sys/user/userRoleList?roleId=` | 该组织 id | 角色成员 |
| POST | `/sys/user/addSysUserRole` | 该组织 id | `{roleId, userIdList:[用户id]}` |
| DELETE | `/sys/user/deleteUserRoleBatch?roleId=&userIds=` | 该组织 id | `userIds` 逗号分隔 |
| PUT | `/sys/tenant/editOwnTenant` | 该组织 id | `{id, 字段: 值}`，一次一项（`name`/`trade`/`companyAddress`/`workPlace`/`companyLogo`） |
| POST | `/sys/common/upload` | 该组织 id | multipart：`file` + `biz=logo`；返回的文件地址在 `message` 里 |
| GET | `/sys/dict/queryAllDictItems` | `0` | 取字典 `trade`（`getDictItems/trade` 需要真签名，用这个代替） |
| GET | `/sys/thirdApp/getThirdConfigByTenantId?tenantId=&thirdType=` | 该组织 id | `thirdType`：`dingtalk` / `wechat_enterprise` / `feishu`；返回含明文密钥 |
| POST | `/sys/thirdApp/addThirdAppConfig` / `editThirdAppConfig` | 该组织 id | `{id?, tenantId, thirdType, corpId, agentId, clientId(AppKey), clientSecret(AppSecret), status}` |
| DELETE | `/sys/thirdApp/deleteThirdAppConfig?id=` | 该组织 id | 取消绑定 |
| GET | `/sys/thirdApp/sync/dingtalk/departAndUser/toLocal`（飞书把 `dingtalk` 换成 `feishu`） | 该组织 id | 同步部门和用户到本地 |
| GET | `/online/lowApp/tenantAppList?tenantId=[&searchKeyWord=&openStatus=]` | 该组织 id | 应用列表（拥有者名在 `realname`） |
| PUT | `/online/lowApp/edit` | 该组织 id | `{id, openStatus: 1 开启 / 0 关闭}` |
| PUT | `/online/lowAppAuth/doManage` | 该组织 id | `{id: 应用id, tenantId}` |
| PUT | `/online/lowApp/changeOwner` | 该组织 id | `{id: 应用id, ownerId: 用户id}` |
| GET | `/sys/position/list` | 该组织 id | 职位列表 |
| POST | `/sys/position/add` / `/sys/position/edit` | 该组织 id | `{name}` / `{id, name}` |
| DELETE | `/sys/position/delete?id=` | 该组织 id | 删除职位 |
| GET | `/sys/position/getPositionUserList?positionId=` | 该组织 id | 职位成员 |
| POST | `/sys/position/savePositionUser?userIds=&positionId=` | 该组织 id | 加成员，`userIds` 逗号分隔 |
| DELETE | `/sys/position/removePositionUser?userIds=&positionId=` | 该组织 id | 移出成员 |
| GET | `/sys/user/list` | 该组织 id | 组织成员 |
| POST | `/sys/user/add` | 该组织 id | `{loginType:"phone"|"email", username, phone/email, realname, password, selecteddeparts:"部门id,…", post, workAddress}` |
| POST | `/sys/tenant/invitationUser?phone=&departId=` | 该组织 id | 邀请已注册用户；**需签名** `X-Sign` + `X-TIMESTAMP`（参数只放 URL、全部参与签名；不签报「Sign签名校验失败」，脚本 `call(..., sign=True)` 已处理） |
| PUT | `/sys/user/batchEditUsers` | 该组织 id | `{userIds:"[\"用户id\"]", selecteddeparts:"部门id,…"}`（`userIds` 是 JSON 字符串） |
| DELETE | `/sys/tenant/deleteUser?id=&password=` | 该组织 id | 删除成员 |
| GET | `/sys/sysDepart/queryTreeList` | 该组织 id | 部门树（`children` 嵌套） |
| POST | `/sys/sysDepart/add` | 该组织 id | `{departName, parentId}`（顶级 `parentId:""`） |
| GET / PUT | `/sys/user/getUpdateDepartInfo?id=` / `/sys/user/doUpdateDepartInfo` | 该组织 id | 读 / 存 `{departId, departName, parentId, hasSub, chargePerson:[用户id], chargePersonList:[用户id]}` |
| GET | `/sys/sysDepart/getUsersByDepartTenantId?departId=` | 该组织 id | 部门成员（负责人候选） |
| DELETE | `/sys/sysDepart/delete?id=` | 该组织 id | 删除部门 |
| GET | `/sys/tenant/getTenantPackInfo?tenantId=&packCode=` | 该组织 id | 某类管理员的 `packId`、`packName`、`userList` |
| POST | `/sys/tenant/addTenantPackUser` | 该组织 id | `{packId, packName, tenantId, userId:"id1,id2", realname:"名1,名2"}` |
| PUT | `/sys/tenant/deleteTenantPackUser` | 该组织 id | `{packId, packName, tenantId, userId, realname}`（一次一人） |

- `X-Tenant-Id` 不能留 `desform_utils` 默认的 `1`：账号不在 1 号租户时整条请求 401。
- 界面「审批」会弹出用户编辑抽屉并顺带保存用户资料，那是另一件事。脚本只改加入状态，**不要**为此调用户编辑接口（`PUT /sys/user/edit` 整条回写会清空用户的组织关联，见 `desform-lowapp.md`「角色成员 / 用户租户关系」节）。
