import json
from typing import Iterator

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from workflow import make_llm, run_until_before_last
from nodes.itinerary_sysnthesizer import itinerary_synthesizer_stream

# 创建一个实例对象（容器），拥有路由/接口、中间件等功能
# 路由就是@app.get()、@app.post()等装饰器
# 中间件就是app.add_middleware()，用于处理请求和响应
# 创建好容器还无法运行，必须靠unicorn运行
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def index():
    return FileResponse("static/index.html")


def _sse_frame(chunk: str) -> str:
    """把文本分片包成 SSE 帧，保留其中的换行。"""
    return "data: " + chunk.replace("\n", "\ndata: ") + "\n\n"


@app.get("/chat")
async def chat(query: str = Query(...)):
    def gen() -> Iterator[str]:
        try:
            llm = make_llm()
            state = run_until_before_last(query, llm)
            if state.get("stop_reason") not in (None, "none"):
                # 前置节点早停（如信息缺失），一次性推送已有提示文本
                text = state.get("output_text") or ""
                if isinstance(text, (dict, list)):
                    text = json.dumps(text, ensure_ascii=False, indent=2)
                else:
                    text = str(text)
                yield _sse_frame(text)
            else:
                # 最后一个节点真实流式输出，逐 chunk 推给前端
                for piece in itinerary_synthesizer_stream(state, llm):
                    yield _sse_frame(piece)
        except Exception as e:
            yield f"data: [ERROR] agent 执行异常: {e}\n\n"
        yield "data: [DONE]\n\n"

    # media_type告知EventSource这是一个sse流，保证浏览器能正常识别data
    return StreamingResponse(gen(), media_type="text/event-stream")
