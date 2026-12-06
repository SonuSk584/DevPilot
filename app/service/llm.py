from langchain_groq import ChatGroq

from app.core.config import settings
from app.prompt.system import chat_prompt
from app.prompt.planner import planner_prompt
from app.prompt.repository_analyst import repository_analyst_prompt
from app.prompt.coder import coder_prompt
from app.prompt.reviewer import reviewer_prompt
from app.prompt.retry_intelligence import retry_intelligence_prompt
from app.schemas.plan import TaskPlan
from app.schemas.repository import RepositoryAnalysis
from app.schemas.coder_edits import CoderOutput
from app.schemas.review import ReviewResult
from app.schemas.retry import RetryAnalysis


from langchain_openai import ChatOpenAI
from app.core.config import settings




def get_llm(max_tokens: int | None = None, reasoning_effort: str | None = None):
    kwargs = {}
    if max_tokens:
        kwargs["max_tokens"] = max_tokens
    if reasoning_effort:
        kwargs["reasoning_effort"] = reasoning_effort
        
    kwargs["model_kwargs"] = {"include_reasoning": True}

    return ChatGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY.get_secret_value(),
        temperature=0,
        max_retries=3,
        timeout=90,
        **kwargs,
    )


def get_chat_chain():
    return chat_prompt | get_llm()


def get_planner_chain():
    llm = get_llm(reasoning_effort="low").with_structured_output(TaskPlan)
    return planner_prompt | llm


def get_repository_analyst_chain():
    llm = get_llm(reasoning_effort="low").with_structured_output(RepositoryAnalysis)
    return repository_analyst_prompt | llm


def get_coder_chain():
    llm = get_llm(max_tokens=4000, reasoning_effort="low").with_structured_output(CoderOutput)
    return coder_prompt | llm


def get_reviewer_chain():
    llm = get_llm().with_structured_output(ReviewResult)
    return reviewer_prompt | llm


def get_retry_intelligence_chain():
    llm = get_llm(reasoning_effort="low").with_structured_output(RetryAnalysis)
    return retry_intelligence_prompt | llm