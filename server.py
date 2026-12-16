"""まるばつゲーム: 人はブラウザ、AIはMCP(Streamable HTTP)から同じ盤面で対戦する最小サーバー。

部屋(room)ごとに盤面が分かれる。ブラウザは /?room=abc 、AIは各ツールの引数 room:"abc"。
依存ライブラリなし。起動: python3 server.py  (PORT環境変数でポート変更)
"""
import json, os, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

LOCK = threading.Lock()
ROOMS = {}  # room -> {"board": [...], "turn": "○", "winner": None}
ROOM_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


def clean_room(value):
    value = str(value or "main")
    return value if ROOM_RE.match(value) else "main"


def game(room):
    return ROOMS.setdefault(room, {"board": [""] * 9, "turn": "○", "winner": None})


def check(board):
    for a, b, c in [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return "draw" if all(board) else None


def state(room):
    g = game(room)
    return {"room": room, "board": list(g["board"]), "turn": g["turn"], "winner": g["winner"]}


def move(room, pos, mark=None):
    with LOCK:
        g = game(room)
        if g["winner"]:
            return {"error": "game over", **state(room)}
        if mark and mark != g["turn"]:
            return {"error": f"not your turn (now {g['turn']})", **state(room)}
        if not isinstance(pos, int) or not (0 <= pos < 9) or g["board"][pos]:
            return {"error": "invalid position", **state(room)}
        g["board"][pos] = g["turn"]
        g["winner"] = check(g["board"])
        if not g["winner"]:
            g["turn"] = "×" if g["turn"] == "○" else "○"
        return state(room)


def reset(room):
    with LOCK:
        ROOMS[room] = {"board": [""] * 9, "turn": "○", "winner": None}
        return state(room)


HTML = """<!doctype html><html lang=ja><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>まるばつ</title>
<style>body{font-family:sans-serif;text-align:center;margin:24px}
button.cell{width:92px;height:92px;font-size:48px;margin:4px;vertical-align:top}
#s{font-size:20px;min-height:28px} .sub{color:#666;font-size:14px}</style>
<h1>まるばつゲーム</h1><p id=s></p><div id=b></div>
<p><button onclick="resetGame()">リセット</button></p>
<p class=sub id=room></p>
<script>
const room=new URLSearchParams(location.search).get('room')||'main';
document.getElementById('room').textContent='部屋: '+room+'（同じURLを開いた人・AIと対戦）';
async function load(){
  const d=await(await fetch('/state?room='+encodeURIComponent(room))).json();
  document.getElementById('s').textContent=
    d.winner?(d.winner=='draw'?'引き分け':d.winner+'の勝ち'):d.turn+'の番';
  const b=document.getElementById('b'); b.innerHTML='';
  d.board.forEach((v,i)=>{
    const x=document.createElement('button'); x.className='cell'; x.textContent=v;
    x.onclick=async()=>{await fetch('/move',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({position:i,room})}); load();};
    b.appendChild(x);
    if(i%3==2) b.appendChild(document.createElement('br'));
  });
}
async function resetGame(){
  await fetch('/reset',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({room})}); load();
}
load(); setInterval(load,1000);
</script></html>"""

TOOLS = [
    {"name": "get_state", "description": "まるばつゲームの盤面を見る。boardは左上から右下へ0-8の9マス。",
     "inputSchema": {"type": "object", "properties": {
         "room": {"type": "string", "description": "部屋名。省略すると main"}}}},
    {"name": "make_move", "description": "指定したマス(0-8)に今の手番の印を置く。markに自分の印(○か×)を入れると手番違いを弾ける。",
     "inputSchema": {"type": "object", "properties": {
         "position": {"type": "integer", "minimum": 0, "maximum": 8},
         "mark": {"type": "string", "enum": ["○", "×"]},
         "room": {"type": "string", "description": "部屋名。省略すると main"}},
         "required": ["position"]}},
    {"name": "reset_game", "description": "盤面をリセットして○の番から始める。",
     "inputSchema": {"type": "object", "properties": {
         "room": {"type": "string", "description": "部屋名。省略すると main"}}}},
]


def call_tool(name, args):
    room = clean_room(args.get("room"))
    if name == "get_state":
        return state(room)
    if name == "make_move":
        return move(room, args.get("position"), args.get("mark"))
    if name == "reset_game":
        return reset(room)
    return {"error": f"unknown tool: {name}"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_bytes(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def send_json(self, code, obj):
        self.send_bytes(code, json.dumps(obj, ensure_ascii=False).encode(),
                        "application/json; charset=utf-8")

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw or b"{}")
        except Exception:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/state":
            room = clean_room(parse_qs(u.query).get("room", ["main"])[0])
            self.send_json(200, state(room))
        elif u.path == "/healthz":
            self.send_bytes(200, b"ok", "text/plain")
        elif u.path == "/mcp":
            # ステートレス運用: サーバーからのSSE通知は使わない
            self.send_json(405, {"jsonrpc": "2.0", "id": None,
                                 "error": {"code": -32000, "message": "Method Not Allowed"}})
        else:
            self.send_bytes(200, HTML.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        u = urlparse(self.path)
        req = self.read_json()
        if u.path == "/move":
            self.send_json(200, move(clean_room(req.get("room")),
                                     req.get("position"), req.get("mark")))
        elif u.path == "/reset":
            self.send_json(200, reset(clean_room(req.get("room"))))
        elif u.path == "/mcp":
            self.handle_mcp(req)
        else:
            self.send_json(404, {"error": "not found"})

    def handle_mcp(self, req):
        method = req.get("method", "")
        params = req.get("params") or {}
        rid = req.get("id")
        if method.startswith("notifications/"):
            self.send_bytes(202, b"", "text/plain")
            return
        if method == "initialize":
            wanted = params.get("protocolVersion")
            version = wanted if wanted in SUPPORTED_PROTOCOLS else "2025-03-26"
            result = {"protocolVersion": version,
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "marubatsu-mcp", "version": "0.2.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            out = call_tool(params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text",
                                   "text": json.dumps(out, ensure_ascii=False)}],
                      "structuredContent": out,
                      "isError": "error" in out}
        else:
            self.send_json(200, {"jsonrpc": "2.0", "id": rid,
                                 "error": {"code": -32601,
                                           "message": f"method not found: {method}"}})
            return
        self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": result})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    print(f"http://localhost:{port}  (MCP: /mcp)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
