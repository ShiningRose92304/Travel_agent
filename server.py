import asyncio
import json
from typing import Iterator

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from workflow import run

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


@app.get("/chat")
async def chat(query: str = Query(...)):
    error = None
    try:
        # 放线程池，避免阻塞事件循环
        # run是workflow引入的方法
        result = await asyncio.to_thread(run, query)
        text = result.get("output_text") or ""
    except Exception as e:
        text = ""
        error = f"[ERROR] agent 执行异常: {e}"

    # 对agent返回文本进行二次加工，目的是浏览器前端解析不会乱码
    if not error:
        if isinstance(text, (dict, list)):
            #dict字典需要转成json字符串
            text = json.dumps(text, ensure_ascii=False, indent=2)
        else:
            # 兜底处理
            text = str(text)

    # gen()是一个生成器，一段段产出sse协议规定的数据帧
    # sse协议：data: <数据>\n\n，只有\n\n结尾 浏览器EventSource才会把他当成一条独立的onMessage事件处理
    """
    注意，后端一次性等待agent生成完整text，然后模拟切割分片流式传递给前端。这不是真正的流式响应
    """
    def gen() -> Iterator[str]:
        if error:
            yield f"data: {error}\n\n"
        else:
            step = 8  
            # 8个字符作为一个分片
            for i in range(0, len(text), step):
                # 如果这8个字符作为一组，但是出现了\n，那么，把\n换成\ndata: 
                # 举例子：原 chunk：abc\n123 替换后 abc\ndata: 123
                # 这样浏览器展示就是
                """
                data: abc
                data: 123
                """
                chunk = text[i:i + step].replace("\n", "\ndata: ")
                yield f"data: {chunk}\n\n"
        yield "data: [DONE]\n\n"

    # media_type告知EventSource这是一个sse流，保证浏览器能正常识别data
    return StreamingResponse(gen(), media_type="text/event-stream")
