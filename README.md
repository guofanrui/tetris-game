# Tetris

一个使用 Python 和 Pygame 编写的单文件俄罗斯方块游戏。

## 运行

需要 Python 3 和 Pygame：

```bash
python3 -m pip install -r requirements.txt
python3 tetris.py
```

## 操作

| 按键 | 功能 |
| --- | --- |
| `←` / `→` | 左右移动 |
| `↑` | 旋转 |
| `↓` | 软降 |
| `Space` | 硬降 |
| `P` | 暂停 / 继续 |
| `R` | 重新开始 |
| `M` | 静音 / 取消静音 |
| `Enter` | 开始游戏 / 返回菜单 |
| `Esc` | 退出 |

游戏提供三档初始难度。每次消除 10 行会提升一级，下落速度随等级提高。最高分保存在游戏目录中；运行 macOS `.app` 时则保存在 `~/Library/Application Support/Tetris/`。

## 构建 macOS 应用

在 macOS 上安装 Pygame 后运行：

```bash
./build_app.sh
```

脚本会生成 `Tetris.app`。这是一个本机生成物，默认不会被 Git 跟踪。
