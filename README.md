# Pigeon Agents 汉化补丁（文件级）

《Pigeon Agents》（鸽子特工）的简体中文补丁：**直接改写 `game/pigeon.exe` 内嵌的英文界面字符串**（`.rdata` 字符串池），
不是屏幕翻译 / OCR，也不替换任何资源文件。

- 当前规模：**729 条词条，728 条生效，实际替换 1402 处**
- 覆盖：窗口标题与退出确认、主菜单与提示语、设置六页（游戏/声音/图像/操作/举报/鸣谢）、按键绑定、更衣室、
  大厅与联机提示、回放页、造图器标签与快捷键、武器与规则调参说明约 290 条、49 组物件搜索标签（中文关键词）
- 字体：把字体候选表里的 Tahoma / Segoe UI / Consolas 等替换为系统自带 `simhei.ttf`，中文正常渲染

## 用法

```bat
:: 安装（游戏目录含 pigeon.exe）
应用补丁.bat "C:/Program Files (x86)/Steam/steamapps/common/Pigeon Agents/game"

:: 还原
还原.bat "C:/Program Files (x86)/Steam/steamapps/common/Pigeon Agents/game"
```

或手动：

```bash
pip install capstone          # 重定位短标签时需要
python patch.py --game-dir "<...>/Pigeon Agents/game"
python patch.py --restore --game-dir "<...>/Pigeon Agents/game"
python patch.py --dry-run --exe path/to/pigeon.exe --report report.txt   # 只检查不写入
python check.py               # 检查译文 UTF-8 字节数是否超出原文字节数
```

首次运行会在同目录备份原始文件为 `pigeon.exe.orig_zh_bak`，之后每次重建都从该备份重算，可反复覆盖。

## 原理

1. **原地覆盖**：原文与译文都以 UTF-8 存于字符串池，只要 `len(译文) <= len(原文)` 就直接覆盖、尾部补空格，
   指针与长度常量不变。
2. **短标签重定位**：3–5 字节的槽位放不下两个汉字时（如 `Join`→加入、`back`→返回、`Spin`→旋转），
   把新串写入 `.rdata` 的零填充空白区（文件 0x2c19600 起），再修补引用它的
   `lea r64,[rip+disp32]` 与其长度常量（寄存器 `mov r32,imm`、`lea` 后栈槽存长度、`lea` 前 `mov [rsp+x],imm`
   三种写法），以及 `.rdata` 里的 `(ptr,len)` 表项。
3. **中文字体**：字体候选表替换为 `simhei.ttf`（表项长度同步改为 10）。

## 已知限制

- 少数界面标签（`Your name`、`What you wear`、`How you look`、`Quality`、`borderless`、`Map default`、
  `Esc cancels, Backspace clears`、`Key or mouse`、`Gamepad`、`Coming soon` 等）在 exe 里的明文字面量即使改写，
  界面显示的文本也并不取自它（运行时拼接或内嵌资源）——用标记字节实测确认过，无法用字符串补丁处理。
- 主菜单右上资讯面板（`What's New` 等）为联网内容，不在 exe 内。
- 造图器需 Supporter Pack，离线不可进入，其内部页面未实机核验（其调参说明文案已按字符串池译出）。
- 引擎日志 / 报错、UI 自动化标识符保持英文。
- 仅适用于与本次逆向一致的版本（Pigeon Engine 1.015）；游戏更新后偏移可能失效，需从 `orig_zh_bak` 还原再重做。

## 目录

| 文件 | 说明 |
|---|---|
| `patch.py` | 补丁主程序（重定位需 `capstone`，其余仅标准库） |
| `check.py` | 译文长度自查 |
| `refs_idx.json` | 代码 `lea` 引用索引（重定位用） |
| `tr/*.tsv` | 译文表：`英文<TAB>中文`，按界面分文件，可继续增补 |
| `词条报告.txt` | 最近一次应用的逐条命中统计 |
| `补丁说明.md` | 更详细的技术说明 |
| `应用补丁.bat` / `还原.bat` | 一键安装 / 还原 |

## 如何继续扩充

往 `tr/*.tsv` 增加 `英文<TAB>中文` 行 → `python check.py` 看是否超长 → `python patch.py --game-dir ...` 重建即可。
