# Third-party notices

## Stockfish 19

`stockfish.exe` is the unmodified Windows x86-64 universal binary from the [official sf_19 release](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19). The matching [source tree and build instructions](https://github.com/official-stockfish/Stockfish/tree/sf_19) and [source archive](https://github.com/official-stockfish/Stockfish/archive/refs/tags/sf_19.zip) are available from the Stockfish project. Copyright the Stockfish developers. [GNU GPL v3](licenses/Stockfish.txt).

## Maia 3

`maia.py` is a modified CPU-only NumPy policy implementation adapted from [CSSLab/maia3](https://github.com/CSSLab/maia3). The upstream code carries the [GNU AGPL v3](licenses/Maia3.txt). `maia5.npz` contains converted [Maia3-5M model weights](https://huggingface.co/UofTCSSLab/Maia3-5M/tree/b6559de2398d7140b985f28fd2c19fb5e47ddabe) from the University of Toronto CSSLab. The conversion script `export_weights.py` checks the original checkpoint digest, maps tensor names and omits unused tensors. Only re-exporting requires the original checkpoint under `vendor/model/maia3-5m.pt`.

## Dependencies

[python-chess](https://github.com/niklasf/python-chess) is distributed under [GPL v3 or later](licenses/python-chess.txt). Python, NumPy and Pillow are installed separately. Their respective licenses apply. See [SHA256SUMS](SHA256SUMS) for the included runtime assets.
