import sys
from unittest.mock import MagicMock

# Mock langchain dependencies to prevent import errors and execute tests in isolation
mock_langchain_openai = MagicMock()
mock_langchain_agents = MagicMock()
mock_AgentType = MagicMock()

mock_langchain_agents.AgentType = mock_AgentType

sys.modules['langchain_openai'] = mock_langchain_openai
sys.modules['langchain.agents'] = mock_langchain_agents

import pytest
from main import run_real_agent

def test_run_real_agent_success():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    # Setup mock behavior
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock(), MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.return_value = "Mocked CEO response"
    
    # Run the target function
    result = run_real_agent("Who is the current CEO of Microsoft?")
    
    # Assertions
    mock_langchain_openai.ChatOpenAI.assert_called_once_with(temperature=0, model="gpt-4")
    mock_langchain_agents.load_tools.assert_called_once_with(["ddg-search", "wikipedia"], llm=mock_llm)
    mock_langchain_agents.initialize_agent.assert_called_once_with(
        mock_tools,
        mock_llm,
        agent=mock_AgentType.ZERO_SHOT_REACT_DESCRIPTION,
        verbose=True
    )
    mock_agent.run.assert_called_once_with("Who is the current CEO of Microsoft?")
    assert result == "Mocked CEO response"

def test_run_real_agent_failure():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    # Setup mock behavior for failure case
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.side_effect = Exception("OpenAI API key was not found or invalid")
    
    # Run the target function
    result = run_real_agent("Who is the current CEO of Microsoft?")
    
    # Assertions
    assert "Agent execution failed. Did you set OPENAI_API_KEY?" in result
    assert "OpenAI API key was not found or invalid" in result

def test_run_real_agent_empty_input():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.return_value = "Empty input response"
    
    result = run_real_agent("")
    
    mock_agent.run.assert_called_once_with("")
    assert result == "Empty input response"

def test_run_real_agent_extremely_long_input():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.return_value = "Long input response"
    
    long_input = "A" * 1000000  # 1 million characters
    result = run_real_agent(long_input)
    
    mock_agent.run.assert_called_once_with(long_input)
    assert result == "Long input response"

@pytest.mark.parametrize("exception_cls", [ValueError, TypeError, KeyError, RuntimeError])
def test_run_real_agent_standard_exceptions(exception_cls):
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.side_effect = exception_cls("Mocked error")
    
    result = run_real_agent("test query")
    
    assert "Agent execution failed. Did you set OPENAI_API_KEY?" in result
    assert "Mocked error" in result

def test_run_real_agent_base_exception_propagation():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    mock_llm = MagicMock()
    mock_langchain_openai.ChatOpenAI.return_value = mock_llm
    
    mock_tools = [MagicMock()]
    mock_langchain_agents.load_tools.return_value = mock_tools
    
    mock_agent = MagicMock()
    mock_langchain_agents.initialize_agent.return_value = mock_agent
    mock_agent.run.side_effect = KeyboardInterrupt("Ctrl+C pressed")
    
    # KeyboardInterrupt inherits from BaseException, so it should not be caught by 'except Exception'
    with pytest.raises(KeyboardInterrupt) as exc_info:
        run_real_agent("test query")
    
    assert str(exc_info.value) == "Ctrl+C pressed"

def test_run_real_agent_initialization_failure():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    # Simulate API Key validation failure during ChatOpenAI initialization
    mock_langchain_openai.ChatOpenAI.side_effect = ValueError("Did not find openai_api_key")
    
    result = run_real_agent("Who is the current CEO of Microsoft?")
        
    assert "Agent execution failed. Did you set OPENAI_API_KEY?" in result
    assert "Did not find openai_api_key" in result

def test_run_real_agent_load_tools_failure():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    # Reset ChatOpenAI side effect
    mock_langchain_openai.ChatOpenAI.side_effect = None
    mock_langchain_openai.ChatOpenAI.return_value = MagicMock()
    
    # Simulate tool loading failure
    mock_langchain_agents.load_tools.side_effect = RuntimeError("Failed to load tools")
    
    result = run_real_agent("Who is the current CEO of Microsoft?")
        
    assert "Agent execution failed. Did you set OPENAI_API_KEY?" in result
    assert "Failed to load tools" in result

def test_run_real_agent_initialize_agent_failure():
    # Reset mock call histories
    mock_langchain_openai.ChatOpenAI.reset_mock()
    mock_langchain_agents.load_tools.reset_mock()
    mock_langchain_agents.initialize_agent.reset_mock()
    
    # Reset side effects
    mock_langchain_openai.ChatOpenAI.side_effect = None
    mock_langchain_openai.ChatOpenAI.return_value = MagicMock()
    mock_langchain_agents.load_tools.side_effect = None
    mock_langchain_agents.load_tools.return_value = [MagicMock()]
    
    # Simulate agent initialization failure
    mock_langchain_agents.initialize_agent.side_effect = Exception("Failed to initialize agent")
    
    result = run_real_agent("Who is the current CEO of Microsoft?")
        
    assert "Agent execution failed. Did you set OPENAI_API_KEY?" in result
    assert "Failed to initialize agent" in result



