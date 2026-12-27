# duck-finder

[English](README.md) | 繁體中文

問鴨子「剪刀在哪？」，牠會想起剪刀放在哪裡，然後繞過家具走過去給你看。

![鴨子走向剪刀的模擬畫面（2 倍速）](docs/demo.gif)

這個專案在模擬器裡操作 [Microduck](https://github.com/pollen-robotics/microduck) 雙足機器人。**只在模擬器測過，還沒有在真的鴨子上測過。** 非官方專案，與 Pollen Robotics 無關。

## 安裝

需要 Git 和 [uv](https://docs.astral.sh/uv/)，uv 會一併準備好 Python 3.12。不需要顯卡。Mac 需要 M 系列晶片和 macOS 14 以上。

```bash
git clone https://github.com/3xKuan/duck-finder.git
cd duck-finder
uv venv --python 3.12
uv pip install -r requirements.txt
uv run python download_assets.py     # 下載鴨子模型和官方走路模型
```

**Mac 還要多執行一次這行。** 在 macOS 上負責開啟模擬視窗的 `mjpython`，少了它會[找不到 uv 的 Python 函式庫](https://github.com/google-deepmind/mujoco/issues/1923)：

```bash
ln -sf "$(.venv/bin/python -c 'import sys; print(sys.base_prefix)')/lib/libpython3.12.dylib" .venv/
```

## 使用

```bash
uv run python play.py                # Mac 請用 uv run mjpython play.py
```

**問鴨子。** 在終端機輸入「剪刀在哪？」或「我的皮夾咧」，鴨子就會從當下的位置走過去。一次問好幾樣也可以，例如「錢包和鑰匙」，牠會依序帶你去，每到一樣就呱呱叫。中文和英文都聽得懂，但回答是英文。

**自己操控。** 先點一下視窗，再按一下方向鍵：上是前進，左右是轉彎，下是停止。鴨子會持續動作，直到你按下別的鍵。牠正在走向某樣東西時，你也可以隨時接手。

想離開時，在空白行按 Enter，或直接關掉視窗。

- 想改物品、家具或位置，編輯 `data/room.json`。
- 想改變鴨子對自己位置的誤差，修改 `play.py` 的 `POSITION_ERROR`，預設是 5 公分。
- 想教牠新的說法，編輯 `data/vocabulary.json`。

## 測試結果

過關標準在正式測試前就寫在 [`evaluation/criteria.json`](evaluation/criteria.json)。鴨子要走 100 趟，每一趟的家具、物品位置、起點和方向都是隨機的，和開發時用的不同。同樣的 100 趟會重複四次，讓鴨子對自己位置的判斷分別差 0、5、10、15 公分。Pollen Robotics 在真的 Microduck 上[量到的誤差](https://pollen-robotics.com/microduck/blog/microduck-slam/)通常是 3 到 5 公分，最差 15 公分。

| 項目 | 標準 | 0 公分 | 5 公分 | 10 公分 | 15 公分 |
|---|---|---|---|---|---|
| 停在物品 30 公分內 | 100 趟至少 80 趟，而且最多比 0 公分時少 10 趟 | 100 | 100 | 100 | 99 |
| 跌倒 | 少於 5 次 | 0 | 0 | 0 | 0 |
| 一路上沒碰到任何東西 | 100 趟至少 90 趟 | 100 | 100 | 100 | 100 |
| *對照：關掉距離感測器時，停在 30 公分內* | | 100 | 100 | 77 | 62 |

100 題問句也全部聽懂（英文 53 題、中文 47 題，標準是 95%）。每趟時間的中位數是 18 到 19 秒，最久 55 秒。逐趟紀錄在 [`evaluation/results/trips.csv`](evaluation/results/trips.csv)。

```bash
uv run python -m evaluation.run      # 重跑正式測試，4 核心電腦約 3 分鐘
uv run python -m pytest              # 檢查程式邏輯，不需要下載模型
```

### 這個成績不代表什麼

- 測試假設物品**就在記憶中的位置**。東西被移走，鴨子不會去找。
- 鴨子**分不出物品是哪一樣**。距離感測器只看得出地上有個小東西，看不出是什麼，而且牠沒有用相機。
- 定位誤差的大小是固定的。真機還常常**完全報不出位置**，這點沒有模擬。
- 家具地圖完全準確，家具是不會移動的方塊，地板也完全平坦。
- 距離感測器是簡化過的：每個方向只有一個帶隨機誤差的讀數，不會被深色、反光或細長的東西干擾。
- 問題和辨識規則是同一個作者寫的，別人的問法可能會讓它聽不懂。

## 原理

請看 [`docs/how-it-works.md`](docs/how-it-works.md)（英文）。

## 授權

程式碼採用 Apache 2.0。另外下載的鴨子 3D 模型檔由 Pollen Robotics 製作，採用 CC BY-NC-SA 4.0，**僅限非商業用途**；上方的動畫呈現了這些模型，也適用相同授權。詳見 [`NOTICE`](NOTICE)。
