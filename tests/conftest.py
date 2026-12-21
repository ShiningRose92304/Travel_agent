# tests/conftest.py
import pytest
from langchain_core.language_models import FakeListChatModel
from langchain_core.messages import AIMessage

@pytest.fixture
def mock_llm():
    """mock LLM，返回预设字符串，不需要真实API key"""
    return FakeListChatModel(responses=[])

@pytest.fixture
def empty_state():
    """空基础state，每次测试传入，模拟graph输入"""
    return {
        "query_text": "",
        "messages": [],
        "final_answer": None,
        "stop_reason": "none",
        "error": None,
        "trace": [],
        "max_iterator": 5,
        "curr_iterator":0,
        "raw_preferences_text": None,
        "constraints_text": None,
        "poi_list": [],
        "route_list":{},
        "weather_info": None,
        "budget_detail": None,
        "itinerary_draft": None,
        "risks_and_alternatives": None,
        "user_confirmation_required": None,
        "output_text": ""
    }
