# Chess Helper

Chess Helper is a Windows desktop app for studying chess positions. Open a local exercise, paste a FEN, or point the app at a Chess.com or Lichess analysis board. Compare Stockfish's evaluation with the moves Maia predicts a human might choose at a given rating. All analysis runs locally.

## Disclaimer / Fair Play

Use this project only for training, local analysis and studying computer vision or desktop UI design. Do not use engine assistance during games against other people, in competitions, or in any puzzle or training mode that prohibits outside help. Follow the rules of the platform you use. This project is independent of Chess.com and Lichess.

## Quick start

Use Windows 10/11 x64 and 64-bit Python 3.12–3.14 with Tcl/Tk. From the repository root in PowerShell, run

```powershell
python -m pip install -r requirements.txt
python app.py --demo
```

Omit `--demo` to open the regular panel. Stockfish 19, Maia 3 5M and the board recognition templates are included. No model download, browser extension, API key, GPU or PyTorch installation is needed.

## Study a position

1. Open a permitted analysis board with all 64 squares visible. Press **F8** to find the board. If detection fails, use **Выделить** to select the board manually. For a position without a browser, choose **FEN**.
2. Check the miniature board, orientation and side to move. The app uses coordinate labels, last-move highlights and legal transitions. Manually correct ambiguous positions. A screenshot cannot always establish castling rights or en passant availability. Use a full FEN when these matter.
3. Press **F7** to switch between Stockfish and Maia. Select one, two or three lines. Press **F9** to pause or resume. The overlay displays suggestions without playing moves.

The desktop controls are in Russian. **Буллет** sets a short time budget and **Анализ** sets a search depth. **Live** opens profiles, timing, board indicators and arrow styling.

## Features

- **Stockfish 19** ranks variations. A positive score favors White and a negative score favors Black, regardless of board orientation.
- **Maia 3 5M** predicts moves at a selected Elo. Each candidate can show its probability alongside a background Stockfish evaluation. Purple arrows illustrate conditional premoves.
- **Board overlay** includes a vertical evaluation bar, mate-in-1–5 badges, promotion letters, configurable arrow thickness, opacity and glow.
- **Move classification** uses an approximate expected-points model. Estimated loss determines Best, Excellent, Good, Inaccuracy, Mistake or Blunder. Special labels use heuristics. The icons and Russian labels are local assets. Classifications can differ from a chess site's review.
- **Desktop UI** uses dark rounded cards, lime accents, a compact view and short animated tab transitions tuned to the display refresh rate.

## Screenshots

| View | Preview |
| --- | --- |
| Analysis panel | _Screenshot coming soon_ |
| Board overlay and evaluation bar | _Screenshot coming soon_ |
| Live settings | _Screenshot coming soon_ |

<!-- Add approved images under docs/images/ and replace the placeholders above. -->

## Implementation

- Python, Tkinter, NumPy, Pillow and python-chess.
- Windows system DLLs accessed via ctypes for screen capture, hotkeys and transparent windows. Board recognition runs in Python with NumPy and Pillow.
- `app.py` coordinates the UI and background work. `dashboard.py` and `preferences.py` draw the panel and settings.
- `vision.py`, `tracking.py` and `clockread.py` process the board and clocks. `overlay.py` and `windows.py` handle presentation.
- `engines.py`, `maia.py`, `live.py` and `review.py` handle inference, variations and move evaluation.

Run `python -m unittest test_review test_live` on Windows. See [third-party notices](THIRD_PARTY.md) and [asset checksums](SHA256SUMS).
