# TCL 电视 · Home Assistant `media_player`

面向中国区 **TCL+ / T-Cast（tnscreen）** 局域网协议的电视。在 Home Assistant 中添加一台 **TV 类型的 `media_player`**，以及配套的 `remote` 实体。不经过 TCL 云账号。

协议来自对本仓库中 **TCLPlus 5.1.2.1** APK 的静态反编译，并对照 [DusKing1/ha-tcl-tv](https://github.com/DusKing1/ha-tcl-tv) 与 [jarvis2f/tcl-remote](https://github.com/jarvis2f/tcl-remote)。细节见 [docs/protocol.md](docs/protocol.md)。

## 能做什么

| 实体 | 能力 |
|---|---|
| `media_player.<电视>` | 开/关（开=可选红外遥控或 WOL，关=电源切换键）、音量读/写/加减、静音、播放/暂停/停止/下一首/上一首（国行无独立 playback 键，映射到确认/返回/左右）、`select_source` 切换**自定义输入源**（可选 RapidOCR 识别 OSD 作为 `source` 状态）、媒体浏览器 / `play_media` **启动已安装应用** |
| `remote.<电视>` | 与官方 Sony Bravia 一样挂在同一设备下、实体名跟设备名；`remote.send_command` 发送国行实测有效的键（完整命令表见下文）；`screenshot` 截图并保存到 **媒体 → Image upload** |

开机键：在集成条目的 **配置 / Configure** 里选择红外 `remote.*`（Broadlink / Harmony Hub / 小米万能遥控），再从该遥控已学习的码库中**下拉选择**设备与开机指令（实现参考 [ir_television](https://github.com/maozheng92/ir_television)）。设置后，`turn_on` 会调用 `remote.send_command`；遥控留空则仍发 Wake-on-LAN。

输入源：T-Cast **不能**枚举 HDMI 口。在同一配置菜单的 **输入源** 中手动添加、修改、删除、隐藏，并**列出全部输入源拖动排序**。每个输入源的按键序列先选类型（本集成按键或按钮实体），再勾选内容，然后为每一项填写重复次数（例如：输入源 ×1 → 右 ×2 → 确认 ×1）。可再追加另一组，以便本机键和按钮实体混用。`select_source` 只列出未隐藏的自定义输入源。

输入源状态：协议没有当前 HDMI 回报。可在选项 **输入源识别** 里填写 RapidOCR 地址（例如 `http://192.168.1.1:9003/ocr`）。控制口连上之后（不只是点 `media_player.turn_on`）、以及每次 `select_source` 之后，集成会截图（OSD 仍可见、视频层常为黑屏），按下述方式发给 RapidOCR，用识别文字匹配已配置的输入源名称（`HDMI 1` 与 `HDMI1` 视为相同），写入 `media_player.source`：

```bash
curl -X POST "http://192.168.1.1:9003/ocr" -F "file=@a.jpeg"
```

表单字段是 `file`。若服务端 422 要求其它字段名（如官方 RapidOCRAPI 的 `image_file` / `image_data`），会再试一次。OSD 上的 `HDMI3暂无发现信号源` 会对应到配置里的 **`HDMI 3`**（与官方 Sony Bravia 一样：`source` 必须是 `source_list` 里的原名，HomeKit 电视输入源才跟得上）。每个输入源可另填 **识别关键字**（多个用逗号分隔）；留空则仍用名称匹配。关机时 Home Assistant 会藏掉标准 `source` 字段，集成把它保留在实体属性里；重启后恢复上次的源名。原始识别结果在属性 `source_ocr`。URL 留空则关闭；切源失败时仍保留刚才按下的源名。视频层截成黑屏不影响 OSD 文字识别。

HomeKit 电视配件的名称和输入源名称来自 Home Assistant（设备名 / 输入源列表）。请在 **HA 设备** 或本集成的输入源名称里改名；只在家庭 App 里改的名字会在 Home Assistant 重启后被写回。iOS 控制中心遥控器由 **media_player**（`device_class: tv`）提供，与官方 Sony Bravia 相同：方向键 / 确认 / 返回 / 主页走 `homekit_tv_remote_key_pressed`，音量和播放/暂停走 `media_player` 服务。不要把 `remote.*` 再加进 HomeKit。升级后 HomeKit 电视配件会因能力位对齐索尼而重建一次，家庭 App 里只在那边改过的名字需要再改一次。

已安装应用**不出现在输入源列表**（与官方 Sony Bravia 集成相同）：在媒体播放器的 **媒体浏览器 → Applications** 里打开，或用 `media_player.play_media`（`media_content_type: app`）。

**离线只表示控制链路不可达，不证明关机。** 电源键是切换。未开启 OCR 时，集成不知道当前输入源、前台应用、播放内容和精确亮屏状态。

电视首次添加时必须已开机。控制口 TCP **6553**，发现 UDP **6537**。可直接填 IP。建议在路由器里固定地址。

> 仅用于可信局域网。协议使用应用内固定 AES 密钥，不能当作认证。不要把电视控制端口或未加固的 Home Assistant 暴露到公网。

## 安装

把 `custom_components/tcl_tv/` 复制到 Home Assistant 配置目录：

```text
<config>/custom_components/tcl_tv/manifest.json
```

集成图标来自 TCLPlus 应用的 `@mipmap/ic_app`，放在 `custom_components/tcl_tv/brand/`（Home Assistant 2026.3+ 会自动使用）。

重启 Home Assistant。设置 → 设备与服务 → 添加集成 → **TCL TV** → 填写电视 IP。

选项页脚脚本在 `frontend/`，启动时自动安装到 `config/www/tcl_tv/`（`/local/tcl_tv/`）。集成目录里**没有** `www/`。升级后请**硬刷新 HA 前端**（Ctrl+Shift+R）。

HACS 自定义仓库也可指向本仓库（类别选 Integration）。正式版用 GitHub Release。

## 示例

```yaml
action: media_player.volume_set
target:
  entity_id: media_player.living_room
data:
  volume_level: 0.2
```

```yaml
action: media_player.select_source
target:
  entity_id: media_player.living_room
data:
  source: HDMI 1
```

```yaml
action: media_player.play_media
target:
  entity_id: media_player.living_room
data:
  media_content_type: app
  media_content_id: 云视听小电视
```

`play_media` 的 `media_content_id` 可以是应用名称或 Android 包名。

## `remote.send_command`

国行实测有效的键通过本集成的 `remote` 实体发送（Universal Remote Card 可用；实体属性 `commands` 列出同一组名字）。`command` 可以是单个字符串，或按输入源宏那样的**按键列表**（每项一发，中间隔 `delay_secs`）：

```yaml
action: remote.send_command
target:
  entity_id: remote.living_room
data:
  command: back
```

```yaml
action: remote.send_command
target:
  entity_id: remote.living_room
data:
  command:
    - source
    - right
    - ok
  delay_secs: 0.4
  # 可选：num_repeats（整组重复次数）
```

只列出**国行实测会响应**的键。APK 里即使有 `channelUpKeyAction` / 数字码，国行固件也可以忽略对应的 `149` 整数。`remote.send_command` 也接受 iOS 控制中心 / Sony IRCC 别名（`arrow_up`、`Confirm`、`select`、`exit` 等），内部仍发同一组 `149` 码。

### 全部具名命令

| 命令 | 码 | 作用 |
|---|---:|---|
| `up` | 11 | 上 |
| `down` | 12 | 下 |
| `left` | 13 | 左 |
| `right` | 14 | 右 |
| `ok` | 15 | 确认 |
| `back` | 16 | 返回 |
| `menu` | 18 | 菜单 |
| `home` | 19 | 主页 |
| `power` | 20 | 电源。这是**切换**，不是幂等开/关机 |
| `volume_up` | 21 | 音量 + |
| `volume_down` | 22 | 音量 − |
| `mute` | 23 | 静音**切换**。`media_player` 静音/取消静音也走这键（`149>>23`）。MagiConnect 的 `131>>true/false` 在国行上可能只能静音、不能取消 |
| `source` | 29 | 打开电视上的输入源菜单。这不是 `media_player.select_source` |
| `smart_tv` | 45 | 智能电视。Linux TV 上 TCL+ 用来当主页 |
| `screenshot` | — | 截当前画面。别名 `截图`。发 `225>>`，从电视 HTTP（常见端口 6554）拉图，写入 **媒体 → Image upload**。文件名是「电视名 + 时间」。视频层可能截成黑屏，OSD 仍可见。不是 `149` 键 |

```yaml
action: remote.send_command
target:
  entity_id: remote.living_room
data:
  command: screenshot
```

### 其它写法

| 写法 | 作用 |
|---|---|
| `0`–`999` 的十进制字符串 | 未收录的码按原始 `149` 整数发送，供试验 |
| `截图` | `screenshot` 的别名 |
| `live` `tv` `live_tv` `直播` | **不是**按键，调用会报错。TCLPlus H5 `remotekey=0` 只在手机上打开 MagiConnect，不会向电视发 `149` |

自定义输入源**名称**（例如 `HDMI 1`）**不是** `remote.send_command` 的命令。名称只给 `media_player.select_source`：集成按选项里保存的序列发键（可混用本集成按键和 HA `button.*`）。

数字、频道、鼠标、彩键、info/search 等在国行上无效，因此没有具名命令。

进直播用媒体浏览器 / `play_media` 打开电视上的直播应用：

```yaml
action: media_player.play_media
target:
  entity_id: media_player.living_room
data:
  media_content_type: app
  media_content_id: 直播
```

`media_content_id` 填应用名称或包名（与电视 `223>>GET` 列表匹配）。

## 开发

协议模块不依赖 Home Assistant：

```bash
pip install cryptography pytest pytest-asyncio
python -m pytest tests
```

反编译过程（本机，不入库）：

```bash
jadx -d /tmp/jadx-c10 -r classes10.dex
```

重点包：`com.tcl.tcastsdk.mediacontroller`（混淆后的命令/套接字）与 `TCLRemoteControlProxy`。

## 许可

MIT。TCL、TCL+、T-Cast 等名称属于相应权利人；本项目非官方。MIT 不覆盖第三方 APK 或反编译源码。
