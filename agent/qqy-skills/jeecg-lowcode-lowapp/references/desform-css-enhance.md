# CSS 增强（CSS Enhancement）

表单设计器支持通过 CSS 增强自定义表单样式，覆盖默认样式或实现特殊视觉效果。

## JSON 存储位置

CSS 增强存储在 `designFormJson.config` 中：

```json
{
  "config": {
    "expand": {
      "js": "",
      "css": "/* 内联 CSS 代码 */",
      "url": {
        "js": "",
        "css": "/desform/expand/css/custom.css"
      }
    },
    "disableMobileCss": true
  }
}
```

- `expand.css` — 内联 CSS 代码
- `expand.url.css` — 外部 CSS 文件 URL
- `disableMobileCss` — 移动端是否禁用 CSS 增强（默认 `true`）

## 执行机制

1. CSS 通过动态创建 `<style>` 标签注入到 `document.head`
2. 样式 ID 为 `__view-css-expand`（同一表单只有一个样式标签，后加载的覆盖前面的）
3. 如果同时配置了内联 CSS 和外部 CSS URL，两者会合并（内联在前，外部在后）
4. 移动端默认禁用 CSS 增强（`disableMobileCss: true`），可设为 `false` 启用

**核对 2026-10-28 补充：**

- 注入逻辑写在 GenerateForm 的 `device` watcher（`immediate: true`）里：表单创建时执行一次，之后**只在设备类型（PC/移动）切换时**重新执行；设计 JSON 变化不会重新注入 CSS。
- `cssExpand(css, id)` 先删除同 id 的旧 `<style>`，css 为空则直接返回；否则写入 `@charset "UTF-8";\n` + css 并追加到 `document.head`。
- 第 2 点的「同一表单只有一个」应理解为**整个页面只有一个**：所有 GenerateForm 共用 id `__view-css-expand`。页面上再打开另一个表单（如关联记录弹窗、子表单弹窗中的表单）时，后创建的表单会**替换**前一个表单的 CSS 增强（即使它自己没配 CSS，也会把旧样式删掉）。需要跨表单共存的样式，应写在各表单都包含的公共 CSS 里，或用外部 CSS 统一维护。
- 远程 CSS：先注入内联 CSS，远程请求返回 200 后再以「内联 + `\n\n/* --- remote css --- */\n\n` + 远程」整体替换；只有以 `/` 开头的 URL 会拼 `BASE_URL`，超时 6 秒，失败无提示。
- 移动端且 `disableMobileCss` 为真时调用 `cssExpand('', id)`，内联与远程 CSS **都不加载**，并会删除已有的增强样式。
- 低代码应用（敲敲云，`isLowApp`）设计器界面**不显示**「CSS增强」「CSS外部增强」和「移动端禁用CSS增强」（的 `v-if="!isLowApp"`），但通过脚本写入设计 JSON 的 `expand.css` / `expand.url.css` / `disableMobileCss` 运行态照样生效。
- 设计器 CSS 输入框是普通 textarea（无语法提示/格式化），与 JS 增强的 CodeMirror 编辑器不同。

## 常用 CSS 选择器

### 表单整体

```css
/* 表单容器（GenerateForm.vue 最外层） */
.j-generate-form { }

/* 表单项 */
.j-desform-form-item { }

/* 表单标签 */
.el-form-item__label { }

/* 表单内容区域 */
.el-form-item__content { }
```

核对 2026-10-28：`.j-generate-form` 根节点上还会按状态追加 class，可用来区分模式：

```css
/* 仅详情（只读查看）模式生效 */
.j-generate-form.j-detail-action .el-form-item__label { color: #999; }

/* 按表单风格区分：j-form-style__normal / j-form-style__word */
.j-generate-form.j-form-style__normal .el-form-item { margin-bottom: 12px; }
```

### 弹窗容器（核对 2026-10-28）

表单以弹窗打开时外层是 CusDialog（el-dialog，`append-to-body`）：

- class：`cus-dialog-container`，按状态追加 `is-mobile`、`j-antd-dialog`、`is-inner-scroll`、`preview-dialog`（配置了 `dialogOptions.padding` 时）。
- DOM id 为 `dialog_<时间戳>`，每次不同，**不要在 CSS 增强里用 `#dialog_xxx` 选择器**。
- 弹窗内边距/内部滚动高度由 CusDialog 自己注入 `<style id="__cus-dialog-css-expand-<id>">#dialog_xxx .el-dialog__body {padding: ...}</style>`（来源 `config.dialogOptions.padding`，弹窗销毁时会清理）。它是 ID 选择器，优先级高于 class 选择器——改内边距优先改 `dialogOptions.padding`，CSS 增强里覆盖需加 `!important`：

```css
.cus-dialog-container .el-dialog__body { padding: 12px !important; }
```

### 控件类型选择器

通过 `data-widget-type` 属性选择特定类型的控件：

```css
/* 输入框 */
.j-desform-form-item[data-widget-type="input"] { }

/* 日期 */
.j-desform-form-item[data-widget-type="date"] { }

/* 子表 */
.j-desform-form-item[data-widget-type="sub-table-design"] { }

/* 公式 */
.j-desform-form-item[data-widget-type="formula"] { }
```

### 通过 model / key 精确定位字段

每个表单项同时输出 `data-widget-model` 和 `data-widget-key` 两个属性（由 `GenerateFormItem.vue` 渲染），可精确选中单个字段：

```css
/* 通过 data-widget-model 定位（model 是字段数据绑定键） */
.j-desform-form-item[data-widget-model="input_1234567_123456"] {
  /* 特定字段的样式 */
}

/* 通过 data-widget-key 定位（key 是字段唯一标识） */
.j-desform-form-item[data-widget-key="1234567_123456"] {
  background-color: #fffbe6;
}
```

> `data-widget-model` 和 `data-widget-key` 的值可在设计器右侧属性面板底部的「数据绑定Key」处查看。

### Word 风格相关

```css
/* Word 风格栅格 */
.form-grid-word-theme { }

/* Word 风格栅格的列 */
.form-grid-word-theme > .el-col { }

/* Word 风格子表 */
.form-sub-table-word-theme { }
.form-sub-table-word-theme .el-table { }

/* Word 风格子表内嵌栅格 */
.form-sub-table-word-theme.inner-grid { }
```

## 常用样式示例

### 隐藏特定字段标签

```css
.j-desform-form-item[data-widget-model="my_field"] .el-form-item__label {
  display: none;
}
```

### 修改字段宽度

```css
.j-desform-form-item[data-widget-model="my_field"] {
  width: 50% !important;
}
```

### 修改表单标签样式

```css
.el-form-item__label {
  font-weight: bold;
  color: #333;
}
```

### 子表样式定制

```css
/* 子表表头背景色 */
.form-sub-table .el-table th {
  background-color: #e6f7ff !important;
  color: #1890ff;
  font-weight: 600;
}

/* 子表斑马纹 */
.form-sub-table .el-table__row:nth-child(even) {
  background-color: #f6ffed;
}
.form-sub-table .el-table__row:nth-child(odd) {
  background-color: #ffffff;
}

/* 子表行悬停效果（注意：el-table 的 hover 通过 JS 添加 .hover-row 类实现，不能用 :hover 伪类） */
.form-sub-table .el-table__row.hover-row > td {
  background-color: #bae7ff !important;
}
```

### Word 风格边框颜色修改

```css
/* 将 Word 风格默认黑色边框改为灰色 */
.form-grid-word-theme {
  border-color: #d9d9d9;
}
.form-grid-word-theme > .el-col {
  border-right-color: #d9d9d9;
}
.form-sub-table-word-theme .el-table {
  border-color: #d9d9d9;
}
.form-sub-table-word-theme thead th,
.form-sub-table-word-theme tbody td {
  border-bottom-color: #d9d9d9 !important;
  border-right-color: #d9d9d9 !important;
}
```

### 打印样式优化

```css
@media print {
  /* 打印时隐藏操作按钮 */
  .editable-action-btn {
    display: none !important;
  }
  /* 打印时子表不显示滚动条 */
  .form-sub-table-word-theme .el-table__body-wrapper {
    overflow: hidden !important;
  }
}
```

## 外部 CSS 文件

外部 CSS 文件通常放在 JeecgBoot 后端的静态资源目录下：

- 路径格式：`/desform/expand/css/your-theme.css`
- 实际部署位置取决于后端的静态资源配置

> 核对 2026-10-28：远程 CSS 是用 axios 取文本后内联进 `<style>`，不是 `<link>`，因此 CSS 文件里的相对 `url(...)`（图片、字体）会相对**当前页面**解析而不是 CSS 文件所在目录，请写绝对地址；跨域地址需对方允许 CORS（请求会带 `X-Access-Token` 等自定义头，触发预检）。

## desform_utils.py 中设置 CSS 增强

```python
# 在 save_design 的 config 中设置 CSS
config = {
    "expand": {
        "js": "",
        "css": ".el-form-item__label { font-weight: bold; }",
        "url": {
            "js": "",
            "css": ""
        }
    },
    "disableMobileCss": True
}
```

> 核对 2026-10-28（scripts 行为）：`build_design_json` 默认写入 `"disableMobileCss": True`。**已支持（2026-10-28）**：`desform_creator.py` 的 JSON 配置可写顶层 `"disableMobileCss": false`（透传进 `config_overrides`），`expand.js/css/url` 同样直接写在 JSON 顶层 `expand` 里；`create_form(..., config_overrides={"disableMobileCss": False})` 亦可。`expand` 子字段传 `''` 表示显式清空（区分 None）。已有表单改用：
> ```python
> update_design_config('oa_leave', {"disableMobileCss": False, "expand": {"css": ".el-form-item__label{font-weight:bold;}"}})
> ```
> （`scripts/desform_utils.py:3249`，dict 深度合并）

## 注意事项

1. CSS 增强是全局生效的，注意选择器的精确性，避免影响页面其他元素
2. 使用 `!important` 时要谨慎，可能导致后续样式难以覆盖
3. 移动端默认禁用 CSS 增强，如需移动端也生效需设置 `disableMobileCss: false`
4. ~~表单关闭时样式标签会自动清理，不会残留~~
   > **核对 2026-10-28 更正：** GenerateForm 销毁时**不会**删除 `<style id="__view-css-expand">`（的 `beforeDestroy` 只清定时器、重置表单风格、断开富文本观察者）；样式会一直留在 `document.head`，直到下一个 GenerateForm 创建时被替换。会被自动清理的只有 CusDialog 自己的内边距样式 `__cus-dialog-css-expand-<id>`。所以选择器一定要限定作用范围（如以 `.j-generate-form` 开头），避免关闭表单后影响列表页等其他页面。
5. Word 风格（`formStyle: 'word'`）由 `_apply_word_layout` 自动处理，CSS 增强中无需重复设置 Word 主题的基础边框样式
6. 仅预览/使用时 CSS 增强生效，设计器中不生效
   > 核对 2026-10-28 补充：设计器画布本身不注入 CSS 增强，但设计器内点「预览」会创建 GenerateForm 并注入；由于第 4 点不清理，关闭预览后样式会残留在设计器页面上，看到设计器样式异常时刷新页面即可。

## 移动端表单视图样式

移动端表单视图通过 `config.designMobileView = true` 和 `config.disableMobileCss` 控制。

**设备尺寸变量**（mobileView.scss）：
- iPhone 5：320×568px
- iPhone 6/7/8：375×667px
- iPhone 6+：414×736px
- iPad：768×1024px

**移动端布局规则**：
- `designMobileView=true` 时，所有栅格列强制 `span=24`（全宽）
- `disableMobileCss=true`（默认）时移动端禁用自定义 CSS
- 设为 `false` 可让 CSS 增强在移动端也生效

**有 mobileOptions 的控件**：

| 控件 | mobileOptions | 说明 |
|------|--------------|------|
| radio / checkbox | `{inline: true, matrixWidth: 120}` | 横向排列 |
| date / time | `{editable: false}` | 禁用手动输入 |

## 打印样式定制

打印时浏览器进入 `@media print` 模式，以下选择器可定制打印效果：

```css
@media print {
  /* 强制显示背景颜色（checkbox/radio 选中状态） */
  * {
    print-color-adjust: exact !important;
    -webkit-print-color-adjust: exact !important;
  }

  /* 隐藏必填星号 */
  .el-form-item__label::before { display: none; }

  /* 隐藏下拉箭头 */
  .el-select__caret { display: none !important; }

  /* 隐藏占位符 */
  input::placeholder { color: transparent !important; }

  /* 修复 radio/checkbox 边框颜色 */
  .el-radio__input:not(.is-checked) > span.el-radio__inner,
  .el-checkbox__input:not(.is-checked) > span.el-checkbox__inner {
    border-color: #696969 !important;
  }
}
```

**打印模式专用类名**：
- `.j-desform-form-item-printer` — 打印模式表单项
- `.j-desform-form-item-printer-text` — 打印文本
- `.j-editable-printer-text` — 可编辑区域打印文本
- `.j-detail-action` — 详情模式动作（核对 2026-10-28：实际是详情模式下加在 `.j-generate-form` 根节点上的 class，并非仅打印专用）
