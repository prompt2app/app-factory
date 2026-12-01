# JS 增强（JavaScript Enhancement）

表单设计器支持通过 JS 增强在表单加载时执行自定义 JavaScript 代码，实现动态控制字段显隐、值联动、数据校验、HTTP 请求等高级功能。

## JSON 存储位置

JS 增强代码存储在 `designFormJson.config.expand` 中：

```json
{
  "config": {
    "expand": {
      "js": "// 内联 JS 代码",
      "css": "",
      "url": {
        "js": "/desform/expand/js/custom.js",
        "css": ""
      }
    }
  }
}
```

- `expand.js` — 内联 JS 代码（直接写在设计 JSON 中）
- `expand.url.js` — 外部 JS 文件 URL（运行时通过 HTTP 加载）
- 两者可同时使用，内联 JS 先执行，外部 JS 后执行

> **核对 2026-10-28 补充：**
> - 旧数据兼容：渲染前 `updateOldVersionJSON` 会把缺失的 `config.expand` 补成 `{js:'',css:''}`、`expand.url` 补成 `{js:'',css:''}`，`disableMobileCss` 缺省补 `true`；运行时 `getExpand` 再兜底一次。
> - 设计器配置入口（表单属性 →）：「JS增强」用 CodeMirror 编辑器 `JsExpandInput`；**低代码应用（`isLowApp`，敲敲云）界面只显示「JS增强」**，「JS外部增强 / CSS增强 / CSS外部增强」三项被 `v-if="!isLowApp"` 隐藏——但运行态仍会读取设计 JSON 里的 `expand.url.js` / `expand.css` / `expand.url.css`，通过脚本写入照样生效。敲敲云帮助文档：`https://help.qiaoqiaoyun.com/table/jsExpand/global.html`（全局）、`.../jsExpand/button.html`（按钮）。
> - 编辑器快捷键：`Ctrl-Alt-L` / `Shift-Alt-F` 用 prettier 格式化（单引号、printWidth 120），`Ctrl-Space` 自动补全；输入 `api.` / `data.` / `on.` 时弹出内置提示（提示表未列出 `setWidgetLoading`、`onChange/offChange`、`executeAllFillRule`，但它们真实存在）。

> **⛔ 易错点（禁止猜测字段名）：** 设计 JSON 中 JS 增强的字段名是 `config.expand.js`，**不是** `config.jsEnhance`、`config.jsCode` 或其他名称。在预处理模式中通过 Python 直接修改设计 JSON 时，必须写：
> ```python
> # 正确写法
> if 'expand' not in design['config']:
>     design['config']['expand'] = {'js': '', 'css': '', 'url': {'js': '', 'css': ''}}
> design['config']['expand']['js'] = js_code
>
> # 错误写法
> design['config']['jsEnhance'] = js_code  # ❌ 字段名错误
> ```

## 执行时机

JS 增强在表单数据模型（models）初始化完成后执行，即所有字段的默认值已设置完毕。
相当于 Vue 的 `mounted` 阶段之后。

**核对 2026-10-28 补充：**

1. 调用链：`data` watcher（immediate）→ `generateModel(list)` → 等待所有异步默认值（`Promise.all(promiseValues)`）→ `this.models = {...}` → `executeJsExpand()`。
2. `executeJsExpand()` 内：先同步执行内联 `expand.js`（event.type=`global_js_expand`），再用 `execRemoteAPI.get(expand.url.js)` 异步拉取远程脚本，**HTTP 200 才执行**（event.type=`remote_js_expand`），所以远程 JS 总是晚于内联 JS、且晚于首屏。
3. **JS 增强先于填值规则执行**：新增/预览时 `executeRuleByCodeBatch(this.models)` 在 `executeJsExpand()` 之后才调用，且是异步 PUT `/sys/fillRule/executeRuleByCodeBatch`。因此对「配了填值规则的字段」在 JS 里 `setFormData`，会被随后返回的填值规则结果覆盖；同理，远程取值 API（`createRemoteApiWatcher`）也是在 JS 之后创建。需要覆盖时放进 `api.watch` 或 `setTimeout` 里。
4. **可能执行多次**：`generateModel` 每调用一次就执行一次 JS 增强。以下情况会重复执行：表单 `data`（设计 JSON）被替换；配置了业务规则中的「校验」类规则（`bizRules.checkConfig` 非空）时，`initialRuleConfig` 会额外调用一次 `generateModel`→ JS 增强执行 2 次，`api.watch` / `api.onSubmitBefore` 也会被注册 2 次。写有副作用的代码（弹窗、计数、请求）时要做幂等处理，例如用 `vm.__myInited` 标记。
5. 执行时登录用户上下文可能尚未加载完：`api.getContextVar('sysUserCode')` 在用户信息未返回时得到默认值 `''`。

## 执行上下文

JS 代码在一个 IIFE 中执行，接收以下参数：

```javascript
(function (event, data, api, on, moment, vm) {
  // 你的 JS 增强代码写在这里
})(event, data, api, on, moment, vm)
```

**核对 2026-10-28 补充：**

- 实现方式：把代码拼进上面的函数体，创建 `<script>` 追加到 `document.body`，参数通过 `window.J_CLICK_EVENT_OPTIONS['EVENT_<16位随机ID>']` 传入；执行完调用 `done()` 删除 script 标签和 window 上的参数。
- 因为是**普通函数体**：顶层可以 `return` 提前退出；**不能顶层 `await`**（需要时包一层 `(async () => { ... })()`）；`var/let` 都是局部变量，不污染 window；非严格模式下 `this` 为 `window`。
- 错误处理：只有**同步异常**会被 try/catch 捕获，以 `console.group('用户自定义全局JS增强代码运行时出错（时间）')` 打印（按钮为「按钮点击事件运行出错」，远程为「自定义远程全局JS增强代码运行时出错」）。**Promise / watch 回调 / setTimeout 里的异常不会被捕获**；**语法错误**会让整个 script 解析失败，只在控制台报 `SyntaxError`，不会进 group 提示。

### `event` — 触发事件对象（核对 2026-10-28）

| 场景 | event 值 | 出处 |
|------|----------|------|
| 全局内联 JS | `{type: 'global_js_expand', action}` | |
| 全局远程 JS | `{type: 'remote_js_expand', action}` | |
| 按钮点击 JS | 原生 `MouseEvent`（el-button 的 click 事件） |  |

```javascript
if (event && event.type === 'remote_js_expand') {
  console.log('这段代码来自远程 JS')
}
```

### `data` — 表单元数据

```javascript
data.desformCode     // 表单编码（string）
data.action          // 当前操作：'add' | 'edit' | 'detail' | 'preview'
data.isAddAction     // 是否为新增操作（boolean）
data.isEditAction    // 是否为编辑操作（boolean）
data.isDetailAction  // 是否为详情操作（boolean）
data.isPreviewAction // 是否为预览操作（boolean）
```

### `api` — 表单操作 API

#### API 全量清单（核对 2026-10-28）

| 方法 | 签名 | 返回值 | 要点 |
|------|------|--------|------|
| `getFormData` | `(key?)` | 单值 / 整个 models | 不传 key 返回**响应式 models 原对象**（直接改属性会改表单）；大数据模式下大数据控件走 `getBigDataValue` |
| `setFormData` | `(key, value)` | 无 | `vm.$set(models, key, value)`；key 为空时什么都不做 |
| `setFormOptions` | `(model, optionsKey, optionsValue)` | 无 | model 支持字符串、逗号分隔字符串、数组；递归所有布局；**普通赋值**（非 `Vue.set`），对 options 中原本不存在的属性不保证响应式 |
| `setSubTableOptions` | `(subTableModel, model, optionsKey, optionsValue)` | 无 | 只匹配 `type==='sub-table-design'`；两个 model 参数**都**支持字符串/逗号分隔/数组；用 `Vue.set` |
| `setWidgetLoading` | `(model, loading)` | 无 | 设置 `widget.s_loading`，表单项显示 `v-loading` |
| `show` / `hide` | `(model)` | 无 | 等价 `setFormOptions(model, 'hidden', false/true)` |
| `watch` | `(watchItems)` | 无（**不返回取消函数**） | 见下文「监听字段变化」 |
| `onChange` / `offChange` | `(model, callback)` | 无 | 仅大数据模式（`config.bigDataMode`）下的大数据控件有效 |
| `get` | `(url, params?, axiosConfig?)` | Promise<后端 JSON> | = `getAction`，params 走 query |
| `post` | `(url, data?, axiosConfig?)` | Promise<后端 JSON> | = `postAction` |
| `put` | `(url, data?, axiosConfig?)` | Promise<后端 JSON> | = `putAction` |
| `request` | `(url, params, method, axiosConfig?)` | Promise<后端 JSON> | = `httpAction`；method 为 get 时 params 走 query，否则走 body。**api 上没有 `delete`**，用 `api.request(url, params, 'delete')` |
| `executeAllFillRule` | `()` | 无 | 批量执行填值规则，见「其他」中的注意 |
| `onSubmitBefore` | `(fn)` | 无 | **仅全局 JS 可用**，按钮 JS 中为 `undefined` |
| `getContextVar` | `(varName, defVal?)` | 变量值 | defVal 可为函数 |

HTTP 方法返回的是拦截器处理后的 `response.data`（即 `{success, result, message}`），请求自动带 `X-Access-Token`、`X-Tenant-Id`、`X-Low-App-ID`，相对 URL 自动拼 BASE_URL。

#### 数据读写

```javascript
// 获取字段值（传 key 返回单个值，不传返回所有 models 对象）
api.getFormData('field_model')
api.getFormData()  // 返回整个 models 对象

// 设置字段值
api.setFormData('field_model', '新值')
```

#### 字段显隐控制

```javascript
// 隐藏字段（设置 options.hidden = true）
api.hide('field_model')

// 显示字段（设置 options.hidden = false）
api.show('field_model')

// 支持批量操作（逗号分隔的 model 字符串或数组）
api.hide('field1,field2,field3')
api.show(['field1', 'field2'])
```

#### 设置控件选项

```javascript
// 设置控件的 options 属性
api.setFormOptions('field_model', 'disabled', true)    // 禁用
api.setFormOptions('field_model', 'placeholder', '请输入')
api.setFormOptions('field_model', 'required', true)    // 设为必填

// 设置加载状态
api.setWidgetLoading('field_model', true)
api.setWidgetLoading('field_model', false)
```

#### 设置子表控件选项（设计子表 sub-table-design）

`api.setFormOptions` 只作用于主表控件，**修改设计子表（sub-table-design）内控件的 options 属性必须用 `api.setSubTableOptions`**。

```javascript
api.setSubTableOptions(
  'sub_table_design_xxx',  // 设计子表 model（第一参）
  'select_xxx',            // 子表字段 model（第二参）
  'options',               // 要修改的 options 属性名（第三参）
  [
    {label: '选项一', value: '1'},
    {label: '选项二', value: '2'}
  ]                        // 属性值（第四参）
)
```

典型场景：主表字段变化时联动修改子表下拉选项。

> 核对 2026-10-28：两个 model 参数都支持逗号分隔或数组批量，例如同时禁用两张子表里的两个字段：
> ```javascript
> api.setSubTableOptions(['sub_a', 'sub_b'], 'price,qty', 'disabled', true)
> ```
> 它修改的是子表**列定义**（对整列所有行生效），不是某一行。

> **⚠️ 编辑回显必须 `immediate: true`（编辑回显关键）**：`api.watch` 默认只在值**变化**时触发。新增时用户操作会触发，但**编辑已有记录时表单加载即带出已选值，不会触发 watch**，导致子表下拉 options 停留在默认值。加 `immediate: true` 让表单加载时立即按当前选中值初始化一次 options。

```javascript
api.watch({
  'activity_type': {
    handler: function(val) {
      var subTableModel = 'signup_detail'   // 设计子表 model
      var subFieldModel = 'member_item'     // 子表字段 model
      if (val === 'sports') {
        api.setSubTableOptions(subTableModel, subFieldModel, 'options', [
          {label: '篮球', value: 'basketball'},
          {label: '足球', value: 'football'},
          {label: '羽毛球', value: 'badminton'}
        ])
      } else if (val === 'art') {
        api.setSubTableOptions(subTableModel, subFieldModel, 'options', [
          {label: '钢琴', value: 'piano'},
          {label: '舞蹈', value: 'dance'},
          {label: '合唱', value: 'chorus'}
        ])
      }
    },
    immediate: true
  }
})
```

> 若切换时需清空目标字段值（如清空已选课程），用 `handler(val, oldVal)` 并在 `val !== oldVal` 时才 `setFormData` 清空——immediate 首轮执行时 `val === oldVal`，不会误清编辑回显值。

#### 监听字段变化

```javascript
// 监听指定字段值变化
api.watch({
  'field_model_1': function(newVal, oldVal) {
    console.log('字段1变化:', oldVal, '->', newVal)
  },
  'field_model_2': {
    handler: function(newVal, oldVal) {
      // 处理变化
    },
    immediate: true  // 立即执行一次（表单加载即触发，编辑回显初始化用）
  }
})
```

> **核对 2026-10-28：**
> - 底层是 `vm.$watch(() => models[key], {...watchItem, handler})`，所以 Vue watch 选项（`immediate`、`deep`）都会透传。
> - 包装后的 handler 只在 `val !== oldVal` 时才回调（immediate 首次除外）。**因此对数组/对象原地修改（如子表 push 一行、checkbox 数组原地变更）即使加 `deep: true` 也不会触发**（引用未变 → `val === oldVal`）；只有整体重新赋值才触发。监听子表行内变化请改用子表控件自身的事件/公式，或在 JS 中对整个数组重新赋值。
> - key 只能是**主表 model**（直接读 `models[key]`），不支持 `'sub_table.field'` 路径。
> - 不返回 unwatch 函数，无法取消；且 JS 增强重复执行时会重复注册（见「执行时机」第 4 点）。

#### HTTP 请求

```javascript
// GET 请求
api.get('/api/data', { param1: 'value1' }).then(res => {
  api.setFormData('result', res.result)
})

// POST 请求
api.post('/api/submit', { key: 'value' }).then(res => {
  console.log(res)
})

// PUT 请求
api.put('/api/update', { id: 1, key: 'value' })

// 通用请求
api.request('/api/custom', { data: 'value' }, 'DELETE')
```

#### 提交前校验

```javascript
// 注册提交前回调（返回 false 阻止提交）
api.onSubmitBefore(async function(models, oldModels) {
  // models: 当前表单数据，oldModels: 修改前的数据（编辑时有值）
  if (!models.name) {
    alert('名称不能为空')
    return false  // 阻止提交
  }
  // 可以在这里修改数据
  models.submit_time = new Date().toISOString()
  return true  // 允许提交
})
```

> **核对 2026-10-28：**
> - 可多次调用，函数按注册顺序依次 `await`；**只有严格返回 `false` 才中断**，返回 `undefined`/其他值视为通过。
> - 回调内抛异常会被 `console.error('执行 submitBefore 出错：', e)` 吞掉并**视为通过**（继续下一个），所以校验失败一定要 `return false`，不要用 `throw`。
> - 中断时 `getData()` 以字符串 `'校验失败'` reject，平台不会自动展示你的提示，需自己 `alert` / `vm.$message.warning(...)`。
> - 执行时机：`getData()` 中表单项与子表校验 Promise 全部结束后、组装提交数据之前；`models` 是即将提交的对象（大数据模式下为 `getBigDataModels()` 结果），直接修改即可改变提交内容；`oldModels` 为表单 `value` prop（编辑时为原数据）。
> - 传入非函数时只打印 `onSubmitBefore参数必须是函数`。
> - **按钮点击事件 JS 中 `api.onSubmitBefore` 为 `undefined`**（未传入），只能在全局 JS 增强中注册。

#### 控件状态控制

```javascript
// 设置控件加载状态（显示 loading 动画）
api.setWidgetLoading('field_model', true)
api.setWidgetLoading('field_model', false)

// 设置控件 options 属性
// model 支持字符串或数组（批量设置）
api.setFormOptions('field_model', 'disabled', true)
api.setFormOptions(['field1', 'field2'], 'hidden', true)
```

#### 大数据模式事件（bigDataMode=true 时可用）

```javascript
// 监听控件 change 事件
api.onChange('field_model', function(value) {
  console.log('值变化:', value)
})

// 取消监听
api.offChange('field_model', handler)
```

#### 获取当前数据 ID

通过解析 URL 路径获取当前编辑/详情的数据 ID：

```javascript
// URL 格式：/desform/edit/{formCode}/{dataId} 或 /desform/detail/{formCode}/{dataId}
function getId() {
  var match = /\/desform\/(edit|detail)\/.+\/(.+)$/.exec(
    window.location.pathname
  );
  if (match && match.length === 3) {
    return match[2];
  }
  return "";
}

// 使用示例
var dataId = getId()
if (dataId) {
  console.log('当前数据ID:', dataId)
  // 可用于调用后端接口
  api.get('/api/some-endpoint', { id: dataId }).then(res => {
    // 处理返回数据
  })
}
```

> **注意：** 仅在编辑（edit）和详情（detail）模式下 URL 中包含数据 ID，新增模式下无法获取。

> **核对 2026-10-28 补充：** 全局 JS 中 `vm` 就是 GenerateForm 实例，它有计算属性 `dataId`：新增时为 `null`，否则取 `value._id ?? value.id ?? window.desformDataId`。不依赖 URL 格式，弹窗/嵌入场景也可用：
> ```javascript
> var dataId = vm.dataId
> if (dataId) {
>   api.get('/api/some-endpoint', { id: dataId })
> }
> ```
> 按钮 JS 中 `vm` 是按钮组件，没有 `dataId`，仍用上面的 URL 解析法。

#### 其他

```javascript
// 获取上下文变量（如 sysDate、sysUserCode 等）
api.getContextVar('varName')

// 批量执行所有填值规则
api.executeAllFillRule()
```

> **核对 2026-10-28：**
> - `getContextVar(varName, defVal = '')`可用变量：`sysDate`（yyyy-MM-dd）、`sysTime`（hh:mm:ss）、`sysUserCode`、`sysUserName`、`sysOrgCode`、`sysCompanyCode`、`sysBasePath`（BASE_URL），以及用户信息接口返回合并进来的字段。用户信息还在加载中或值为空时返回 `defVal`（可传函数）；外链（`isExternal`）场景下返回 `''`。
>   ```javascript
>   var user = api.getContextVar('sysUserName', function () { return api.getContextVar('sysUserCode') })
>   ```
> - `executeAllFillRule()` 读取 `window.fillRuleCodesMap`，而该变量在 JS 增强**执行之后**才被赋值。在页面上第一个表单的 JS 顶层**同步**调用时 `window.fillRuleCodesMap` 为 `undefined`，`Object.keys(undefined)` 会抛错；放到 `api.watch` 回调或 `setTimeout` 中调用。它不返回 Promise（内部 Promise 被丢弃）。

### `on` — 事件监听

```javascript
// 关联记录编辑模式点击提交按钮时触发
on.linkRecordEditSubmit = function(params) {
  // params.desformCode — 关联表单编码
  // params.data — 提交的数据
  // params.getResult() — 获取提交结果
  console.log('关联记录提交:', params.data)
}
```

> **核对 2026-10-28：**
> - `on` 目前只有 `linkRecordEditSubmit` 一个可监听事件。
> - 触发来源：关联记录弹窗（GenerateDialog）点「确定」时 `$root.$emit('dialog-edit-submit')`；**无论保存成功与否都会触发**。
> - `params.getResult()` 返回 **Promise**，resolve 为 `{success, message}`，需 `await`：
>   ```javascript
>   on.linkRecordEditSubmit = async function (params) {
>     if (params.desformCode === 'order_item') {
>       var res = await params.getResult()
>       if (res.success) { api.executeAllFillRule() }
>     }
>   }
>   ```
> - `params.data` 优先取弹窗表单的 `models`，取不到时调用 `getData()`（校验失败则不触发）。
> - ⚠️ 每次 `runJsCode` 都会**覆盖** `this.expandData`。同时配置内联 JS 和远程 JS 时，远程 JS 执行后会替换掉内联 JS 设置的 `on.linkRecordEditSubmit`——该回调只写在其中一处（建议写在最后执行的远程 JS 里，或只用内联）。

### `moment` — 日期处理库

```javascript
// 获取当前时间
moment().format('YYYY-MM-DD HH:mm:ss')

// 日期加减
moment().add(7, 'days').format('YYYY-MM-DD')
moment().subtract(1, 'months').format('YYYY-MM-DD')

// 日期差值
moment('2024-12-31').diff(moment('2024-01-01'), 'days')  // 365
```

### `vm` — Vue 组件实例

直接访问 Vue 组件实例，可用于高级操作（一般不推荐直接使用）。

> 核对 2026-10-28：全局 JS 中 `vm` = GenerateForm 实例，常用只读属性：`vm.isMobile`（移动端判断）、`vm.dataId`、`vm.action`、`vm.models`、`vm.isAddAction/isEditAction/isDetailAction/isPreviewAction`。按钮 JS 中 `vm` = 按钮组件 `JButton`（无 `isMobile`），用 `vm.$store.getters.isMobile`。
> ```javascript
> var isMobile = vm.isMobile !== undefined ? vm.isMobile : vm.$store.getters.isMobile
> if (isMobile) { api.hide('pc_only_field') }
> ```

## 按钮点击事件 JS（核对 2026-10-28）

「按钮」控件（`type: 'buttons'`）的点击代码存在控件自身的 `widget.event.click`（不在 `config.expand` 中），设计器入口为按钮属性面板「点击事件」。点击时由 调用同一个 `runJsCode`，与全局 JS 的差异：

| 项 | 按钮 JS | 全局 JS |
|----|---------|---------|
| 执行时机 | 每次点击 | 表单初始化后 |
| `event` | 原生 MouseEvent | `{type:'global_js_expand'/'remote_js_expand', action}` |
| `vm` | JButton 组件 | GenerateForm |
| `data.desformCode` | 取注入的 `formKey` | `desformCode` |
| `api.onSubmitBefore` | `undefined` | 可用 |
| 按钮禁用 | 只读状态或 `options.disabled` 时不可点 | — |

```json
{
  "type": "buttons",
  "options": {"text": "计算合计", "type": "primary", "hidden": false, "disabled": false},
  "event": {"click": "var a = Number(api.getFormData('price') || 0); var b = Number(api.getFormData('qty') || 0); api.setFormData('total', a * b)"}
}
```

脚本侧用 `BUTTONS(text=..., btn_type='primary', click_code='...')` 生成（`scripts/desform_utils.py:1781-1800`）。

## 完整示例

### 示例1：根据操作类型控制字段显隐

```javascript
// 新增时隐藏审批字段，编辑时显示
if (data.isAddAction) {
  api.hide('approve_status,approve_user,approve_time')
} else {
  api.show('approve_status,approve_user,approve_time')
}
```

### 示例2：字段联动

```javascript
// 选择类型后自动填充相关字段
api.watch({
  'select_type_model': function(val) {
    if (val === 'urgent') {
      api.setFormData('priority_model', 'H')
      api.setFormOptions('reason_model', 'required', true)
    } else {
      api.setFormData('priority_model', 'M')
      api.setFormOptions('reason_model', 'required', false)
    }
  }
})
```

### 示例3：从后端加载数据填充表单

```javascript
if (data.isAddAction) {
  api.get('/api/defaults', { type: 'leave' }).then(res => {
    if (res.success) {
      api.setFormData('dept_model', res.result.deptName)
      api.setFormData('user_model', res.result.userName)
    }
  })
}
```

### 示例4：提交前数据校验

```javascript
api.onSubmitBefore(async function(models, oldModels) {
  // 验证日期范围
  if (models.end_date && models.start_date) {
    if (moment(models.end_date).isBefore(models.start_date)) {
      alert('结束日期不能早于开始日期')
      return false
    }
  }
  return true
})
```

## 通过 JSON 配置设置 JS/CSS 增强

`desform_creator.py` 的 JSON 配置直接支持 `expand` 字段：

```json
{
  "formName": "请假申请",
  "formCode": "oa_leave",
  "fields": [...],
  "expand": {
    "js": "api.watch({ 'select_model': function(val) { if (val === 'A') { api.hide('field_b') } else { api.show('field_b') } } })",
    "css": ".el-form-item__label { font-weight: bold; }",
    "url": {
      "js": "",
      "css": "/desform/expand/css/custom.css"
    }
  }
}
```

`expand` 中的四个字段均为可选，只需填写需要的部分即可。

## 通过 Python 脚本设置 JS/CSS 增强

`create_form` 和 `save_design` 均支持 `expand` 参数：

```python
create_form('请假申请', 'oa_leave', widgets, layout='auto', expand={
    "js": """
api.watch({
  'select_model': function(val) {
    if (val === 'A') {
      api.hide('field_b')
    } else {
      api.show('field_b')
    }
  }
})
""",
    "css": ".el-form-item__label { font-weight: bold; }",
    "url": {"js": "", "css": ""}
})
```

## 注意事项

1. JS 代码在 `<script>` 标签中执行，享有完整的浏览器 API 访问权限
2. 代码执行出错不会阻断表单加载，但会在控制台输出错误信息
3. `api.watch` 的回调只在值真正变化时触发（`val !== oldVal`），避免不必要的触发
4. 外部 JS URL 支持绝对路径和相对路径（相对于后端服务地址）
   > 核对 2026-10-28 更正/细化：只有以 `/` 开头的地址才会拼接 `BASE_URL`；`custom.js` 这类不以 `/` 开头的相对路径按当前页面地址解析。请求超时 6 秒，自动带 Token/租户/应用头，GET 追加 `_t` 时间戳防缓存。只有 `status === 200` 才执行，请求失败**没有 catch**（只在控制台出现未处理的 Promise 拒绝，不提示用户）。远程脚本须是能直接放进函数体的 JS 文本（不是 ES module，不能 `import/export`），可使用同样的 `api/data/on/moment/vm/event` 参数。
5. 移动端和 PC 端共用同一套 JS 增强代码，需自行判断 `data.action` 或设备类型
   > 核对 2026-10-28：`data` 中**没有**设备字段，判断移动端用 `vm.isMobile`（见上文 `vm` 一节）。
6. （核对 2026-10-28）已有表单只改 JS/CSS 增强，不必重建设计：用脚本 `update_design_config(code, {"expand": {"js": "..."}})`（`scripts/desform_utils.py` 的 `update_design_config`，dict 深度合并，只覆盖传入的子字段）。清空用 `{"expand": {"js": ""}}`（空串覆盖）；`build_design_json` / `save_design` / `create_form` 的 `expand` 也区分 None（不改）与 `''`（显式清空）。
7. **JS 语法检查：已支持（2026-10-28）**。整单保存（`save_design` / `create_form` / `update_form` / `save_design_from_file` / `update_design_config`）前会把 `config.expand.js` 和每个控件的 `event.click`（按钮点击事件）包进 `function __jx(event, data, api, on, moment, vm){ ... }` 跑 `node --check`，语法错误抛 ValueError 不保存（报错行号已换算回原代码）；本机无 node 时打印警告并跳过。只检查语法，不检查运行时错误；远程 `expand.url.js` 不检查。单独检查：
   ```python
   from design_validators import check_js_syntax
   err = check_js_syntax(js_code)   # None = 通过/无 node；字符串 = 错误信息
   ```
   确认要强存：`skip_validate=True`（`desform_creator.py` 用 `--skip-validate`）。
