# 万象拼音简化设置工具

ibus-rime + 万象拼音的 GNOME 风格图形设置工具。

把 Rime / 万象那些复杂 YAML 配置做成了三个图形页面：**在线更新与部署**、**界面与行为**、**词库管理**。只用 GTK4 + libadwaita 和系统 Python，无第三方依赖。

## 功能

### 1. 在线更新与部署

- 更新来源：官方万象仓库 / 自定义 ZIP 直链
- 更新范围：全量 / 仅方案 / 预览方案 / 仅词库 / 仅模型
- 方案版本：Pro / Base / Lite / Pure
- 附加词库多选：诗词、动植物、化学、药品、医学、方言、台风
- Rime 目录：自动探测 / 手动选择 / 重置 / 锁定
- GitHub Token、检查更新
- 白名单保护 + 清理选项
- 开始更新 / 强制更新 / 停止 / **重新部署**
- 运行日志

### 2. 界面与行为

- 每页候选数（1–6）
- 候选横排 / 竖排
- 开机默认英文（Shift 切中文）
- 全拼 / 双拼方案（14 种）
- 模糊音（9 项）
- 保存设置 / 仅重新部署 / 读取当前配置

### 3. 词库管理

- 导入词库：搜狗 txt（自动补声调）或 Rime dict.yaml
- 新词权重可调
- 已挂载词库列表，开关即挂载 / 卸载
- 自定义短语编辑
- 一键备份自定义配置、词库和用户词频

## 使用方法

### 运行

```bash
./run.sh
```

首次运行会自动把**启动器图标**安装到你的用户目录（`~/.local/share/applications/` 和 `~/.local/share/icons/`），之后就可以在 GNOME 应用列表里搜索“万象拼音”直接启动，不用每次都进终端。

也可以直接用系统 Python 启动（不会安装启动器）：

```bash
/usr/bin/python3 wanxiang-gui.py
```

### 系统要求

- Linux + GNOME（或其他支持 GTK4 的桌面）
- Python 3，PyGObject，GTK 4，libadwaita
  - Ubuntu / Debian：`sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`
- 已安装 ibus-rime 和万象拼音词库

### 典型操作

**改候选数 / 横竖排 / 默认英文：**

1. 打开“界面与行为”页
2. 改好选项，点“保存设置”
3. 换一个输入框重新聚焦后再输入（已打开的输入框不会立即切换）

**导入自己的搜狗词库：**

1. 打开“词库管理”页
2. 设置新词权重（默认 100，越大越靠前）
3. 点“选择文件并导入”，选中 `.txt` 或 `.dict.yaml`
4. 工具会自动补声调、转成万象格式、挂载到 `translator/packs`
5. 点“保存并部署”

文件名叫 `sogou.wanxiang.dict.yaml` 也没关系，工具会自动提取词库名、改名并改写内部 `name:` 字段。

**更新万象方案：**

1. 打开“在线更新与部署”页
2. 选择范围和方案版本，按需勾选附加词库
3. 点“开始更新”

你的 `*.custom.yaml`、自定义词库（如 `sogou.dict.yaml`）、用户词频都在白名单里，不会被覆盖。**不要勾“强制更新”**，那会跳过白名单。

### 关于候选数为什么最多 6

万象是“声调全拼”方案，数字键 `1–0` 参与拼音编码（声调辅助筛选）。候选数超过 6 就会和声调键冲突，所以万象官方限制 `page_size <= 6`。想看更多候选请用翻页（`-` / `=`）或辅码筛选。

## 安全设计

- 改配置前自动备份 `*.custom.yaml`（带时间戳）
- 词库导入先校验格式，失败行跳过并列出，不污染词库
- Rime 的 `__patch` / `__include` 等结构只做行级修改，不整文件重写
- 白名单保护用户自定义文件
- 后台线程不直接操作 UI，避免界面崩溃

## 项目结构

```
wanxiang-gui.py          主入口
run.sh                   启动脚本（同时安装启动器和图标）
wanxiang-keyboard.svg    图标源文件
wanxiang-keyboard-*.png  多尺寸图标
lib/
  rime.py                Rime 目录检测、部署、备份
  config.py              custom.yaml 安全行级读写
  pinyin.py              无调拼音转带调拼音
  dicts.py               词库导入与挂载
  updater.py             在线更新
ui/
  page_update.py         在线更新与部署
  page_settings.py       界面与行为
  page_dicts.py          词库管理
  widgets.py             通用组件
```

## 许可

自用工具，欢迎反馈问题。

## 致谢

- [万象拼音](https://github.com/amzxyz/rime_wanxiang)
- [Rime](https://github.com/rime)
