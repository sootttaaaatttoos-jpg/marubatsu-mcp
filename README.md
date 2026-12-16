# まるばつ MCP

人はブラウザ、AIはMCPから、同じ盤面で対戦できる最小サーバー。

- 人: `https://<公開URL>/?room=abc` を開く（roomを変えると別の対戦になる）
- AI: `https://<公開URL>/mcp` にMCP接続し、`get_state` / `make_move` / `reset_game` を使う（引数 `room` で部屋を指定）

Render無料枠で公開する想定。起動: `python3 server.py`
