# Purpose: Verify A2A orchestration selects MCP adapters without import side effects.

import importlib.util
from importlib import import_module
import io
import json
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_ROOT / "src"))

MCP_CLIENT_MODULE = import_module("mcp_client")
ADOBE_MCP_CLIENTS = MCP_CLIENT_MODULE.ADOBE_MCP_CLIENTS


def load_orchestrator():
    module_path = PLUGIN_ROOT / "src" / "a2a_agent_orchestration.py"
    spec = importlib.util.spec_from_file_location("a2a_agent_orchestration_test", module_path)
    module = importlib.util.module_from_spec(spec)
    with patch("mcp_client.subprocess.Popen") as process_start:
        spec.loader.exec_module(module)
    return module, process_start.call_count


class A2AOrchestrationTests(unittest.TestCase):
    def test_import_does_not_start_a_mcp_process(self):
        _, process_start_count = load_orchestrator()

        self.assertEqual(process_start_count, 0)

    def test_cli_routes_selected_tool_through_selected_server(self):
        module, _ = load_orchestrator()

        class FakeClient:
            def __init__(self):
                self.calls = []

            def initialize(self):
                return {"result": {"serverInfo": {"name": "test"}}}

            def list_tools(self):
                return [{"name": "sample_tool"}]

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return "completed"

            def close(self):
                pass

        client = FakeClient()
        arguments = [
            "a2a_agent_orchestration.py",
            "--server",
            "react-aria",
            "--tool",
            "sample_tool",
            "--arguments",
            '{"query": "button"}',
        ]

        with (
            patch.object(module, "create_client", return_value=client),
            patch("sys.argv", arguments),
            redirect_stdout(io.StringIO()),
        ):
            module.main()

        self.assertEqual(client.calls, [("sample_tool", {"query": "button"})])

    def test_default_workflow_preserves_no_argument_call_and_closes_client(self):
        module, _ = load_orchestrator()
        client = Mock()
        client.list_tools.return_value = [
            {"name": "hr_create_account"},
            {"name": "finance_setup_salary"},
            {"name": "tax_generate_forms"},
        ]

        with patch.object(module, "create_client", return_value=client):
            with redirect_stdout(io.StringIO()):
                module.enterprise_workflow()

        client.initialize.assert_called_once_with()
        client.close.assert_called_once_with()

    def test_specialist_task_visits_every_server_and_calls_exact_matches(self):
        module, _ = load_orchestrator()

        class FakeClient:
            def __init__(self, server):
                self.server = server
                self.list_calls = 0
                self.tool_calls = []

            def list_tools(self):
                self.list_calls += 1
                if self.server == "adobe-analytics":
                    return [{"name": "hr_create_account"}]
                return [{"name": "similar_hr_create_account"}]

            def call_tool(self, tool_name, arguments):
                self.tool_calls.append((tool_name, arguments))
                return [{"type": "text", "text": "created"}]

        clients = {server: FakeClient(server) for server in ADOBE_MCP_CLIENTS}
        agent = module.EnterpriseAgent("HR Agent", clients)

        results = agent.execute_task(
            "hr_create_account",
            {"name": "Alice", "dept": "Engineering"},
        )

        self.assertEqual(set(clients), set(ADOBE_MCP_CLIENTS))
        self.assertTrue(all(client.list_calls == 1 for client in clients.values()))
        self.assertEqual(
            clients["adobe-analytics"].tool_calls,
            [("hr_create_account", {"name": "Alice", "dept": "Engineering"})],
        )
        self.assertTrue(
            all(
                not client.tool_calls
                for server, client in clients.items()
                if server != "adobe-analytics"
            )
        )
        self.assertEqual(
            [result["status"] for result in results].count("called"), 1
        )
        self.assertEqual(
            [result["status"] for result in results].count("skipped"), 13
        )

    def test_all_server_workflow_runs_each_specialist_step_in_order(self):
        module, _ = load_orchestrator()

        class FakeClient:
            def __init__(self):
                self.list_calls = 0
                self.tool_calls = []

            def list_tools(self):
                self.list_calls += 1
                return [
                    {"name": "hr_create_account"},
                    {"name": "finance_setup_salary"},
                    {"name": "tax_generate_forms"},
                ]

            def call_tool(self, tool_name, arguments):
                self.tool_calls.append((tool_name, arguments))
                return tool_name

        clients = {server: FakeClient() for server in ADOBE_MCP_CLIENTS}
        with redirect_stdout(io.StringIO()):
            module._run_enterprise_workflow(clients)

        for client in clients.values():
            self.assertEqual(client.list_calls, 3)
            self.assertEqual(
                [tool_name for tool_name, _ in client.tool_calls],
                [
                    "hr_create_account",
                    "finance_setup_salary",
                    "tax_generate_forms",
                ],
            )

    def test_all_server_creation_applies_command_override_only_to_commerce(self):
        module, _ = load_orchestrator()

        class FakeClient:
            def __init__(self, server_cmd=None):
                self.server_cmd = server_cmd

            def initialize(self):
                return {"result": {}}

            def close(self):
                pass

        server_names = list(ADOBE_MCP_CLIENTS)
        with patch.dict(module.ADOBE_MCP_CLIENTS, clear=True):
            module.ADOBE_MCP_CLIENTS.update(
                {server: FakeClient for server in server_names}
            )
            clients, unavailable = module.create_adobe_clients("commerce-mcp")

        self.assertEqual(unavailable, {})
        self.assertEqual(len(clients), len(server_names))
        self.assertEqual(clients["adobe-commerce"].server_cmd, "commerce-mcp")
        self.assertTrue(
            all(
                client.server_cmd is None
                for server, client in clients.items()
                if server != "adobe-commerce"
            )
        )

    def test_cli_selects_all_server_workflow(self):
        module, _ = load_orchestrator()

        with (
            patch("sys.argv", ["a2a_agent_orchestration.py", "--all-servers"]),
            patch.object(module, "enterprise_workflow") as workflow,
        ):
            module.main()

        workflow.assert_called_once_with(all_servers=True, command=None)

    def test_cli_executes_configured_workflow_through_local_wrapper(self):
        module, _ = load_orchestrator()
        workflow = {
            "steps": [
                {
                    "id": "campaigns",
                    "server": "journey-optimizer",
                    "tool_name": "ajo_campaign_list",
                    "arguments": {"category": "MARKETING"},
                }
            ]
        }

        class FakeClient:
            def __init__(self):
                self.calls = []

            def initialize(self):
                return {"result": {}}

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return [{"type": "text", "text": "workflow complete"}]

            def close(self):
                pass

        client = FakeClient()
        with (
            patch.object(module, "create_client", return_value=client),
            patch(
                "sys.argv",
                ["a2a_agent_orchestration.py", "--workflow", json.dumps(workflow)],
            ),
            redirect_stdout(io.StringIO()),
        ):
            module.main()

        self.assertEqual(client.calls, [("run_workflow", workflow)])

    def test_cli_runs_marketer_demo_through_local_wrapper(self):
        module, _ = load_orchestrator()

        class FakeClient:
            def __init__(self):
                self.calls = []

            def initialize(self):
                return {"result": {}}

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return [{"type": "text", "text": "campaign report"}]

            def close(self):
                pass

        client = FakeClient()
        with (
            patch.object(module, "create_client", return_value=client),
            patch(
                "sys.argv",
                ["a2a_agent_orchestration.py", "--marketer-demo", "--channel", "sms"],
            ),
            redirect_stdout(io.StringIO()),
        ):
            module.main()

        self.assertEqual(
            client.calls,
            [("demo_marketer_campaign_workflow", {"channel": "sms"})],
        )

    def test_complete_demo_runs_all_servers_then_marketer_workflow(self):
        module, _ = load_orchestrator()
        events = []

        class FakeClient:
            def initialize(self):
                events.append("initialize")
                return {"result": {}}

            def call_tool(self, tool_name, arguments):
                events.append(("tool", tool_name, arguments))
                return [{"type": "text", "text": "AJO campaign result"}]

            def close(self):
                events.append("close")

        with (
            patch.object(
                module,
                "_run_adobe_server_workflow",
                side_effect=lambda command: events.append(("servers", command)) or [],
            ),
            patch.object(module, "create_client", return_value=FakeClient()),
            redirect_stdout(io.StringIO()),
        ):
            result = module.run_complete_demo("commerce-mcp", "sms")

        self.assertEqual(
            events,
            [
                ("servers", "commerce-mcp"),
                "initialize",
                ("tool", "demo_marketer_campaign_workflow", {"channel": "sms"}),
                "close",
            ],
        )
        self.assertEqual(result["marketer"][0]["text"], "AJO campaign result")

    def test_cli_selects_combined_complete_demo(self):
        module, _ = load_orchestrator()

        with (
            patch(
                "sys.argv",
                [
                    "a2a_agent_orchestration.py",
                    "--complete-demo",
                    "--command",
                    "commerce-mcp",
                    "--channel",
                    "push",
                ],
            ),
            patch.object(module, "run_complete_demo") as complete_demo,
        ):
            module.main()

        complete_demo.assert_called_once_with("commerce-mcp", "push")

    def test_enterprise_workflow_authenticates_calls_and_closes_servers_serially(self):
        module, _ = load_orchestrator()
        events = []

        def make_client_class(server_name):
            class FakeClient:
                def __init__(self, server_cmd=None):
                    self.server_name = server_name

                def initialize(self):
                    events.append((self.server_name, "initialize"))
                    return {"result": {"serverInfo": {"name": self.server_name}}}

                def list_tools(self):
                    events.append((self.server_name, "tools/list"))
                    demo_call = module.ADOBE_DEMO_CALLS[self.server_name]
                    return [
                        {
                            "name": demo_call["tool_name"],
                            "inputSchema": {
                                "properties": {
                                    key: {"type": "string"}
                                    for key in demo_call["arguments"]
                                },
                                "required": list(demo_call["arguments"]),
                            },
                        }
                    ]

                def call_tool(self, tool_name, arguments):
                    events.append((self.server_name, "tools/call", tool_name, arguments))
                    return [{"type": "text", "text": self.server_name}]

                def close(self):
                    events.append((self.server_name, "close"))

            return FakeClient

        servers = ["adobe-analytics", "journey-optimizer"]
        demo_calls = {
            servers[0]: {"tool_name": "findCompanies", "arguments": {}},
            servers[1]: {
                "tool_name": "ajo_campaign_list",
                "arguments": {"category": "MARKETING"},
            },
        }
        clients = {server: make_client_class(server) for server in servers}
        with (
            patch.dict(module.ADOBE_MCP_CLIENTS, clients, clear=True),
            patch.dict(module.ADOBE_DEMO_CALLS, demo_calls, clear=True),
            redirect_stdout(io.StringIO()),
        ):
            results = module._run_enterprise_workflow(
                None,
                all_servers=True,
            )

        self.assertEqual(
            [event[0:2] for event in events],
            [
                (servers[0], "initialize"),
                (servers[0], "tools/list"),
                (servers[0], "tools/call"),
                (servers[0], "close"),
                (servers[1], "initialize"),
                (servers[1], "tools/list"),
                (servers[1], "tools/call"),
                (servers[1], "close"),
            ],
        )
        self.assertEqual([result["status"] for result in results], ["called", "called"])

    def test_enterprise_workflow_continues_after_authentication_failure(self):
        module, _ = load_orchestrator()
        events = []

        class FailsAuthentication:
            def __init__(self, server_cmd=None):
                pass

            def initialize(self):
                events.append("failed-initialize")
                return {"error": {"message": "Adobe sign-in was not completed."}}

            def close(self):
                events.append("failed-close")

        class AuthenticatedClient:
            def __init__(self, server_cmd=None):
                pass

            def initialize(self):
                events.append("next-initialize")
                return {"result": {}}

            def list_tools(self):
                events.append("next-list")
                return [{"name": "findCompanies", "inputSchema": {"properties": {}}}]

            def call_tool(self, tool_name, arguments):
                events.append("next-call")
                return []

            def close(self):
                events.append("next-close")

        with (
            patch.dict(
                module.ADOBE_MCP_CLIENTS,
                {"adobe-analytics": FailsAuthentication, "journey-optimizer": AuthenticatedClient},
                clear=True,
            ),
            patch.dict(
                module.ADOBE_DEMO_CALLS,
                {
                    "adobe-analytics": {"tool_name": "findCompanies", "arguments": {}},
                    "journey-optimizer": {"tool_name": "findCompanies", "arguments": {}},
                },
                clear=True,
            ),
            redirect_stdout(io.StringIO()),
        ):
            results = module._run_enterprise_workflow(None, all_servers=True)

        self.assertEqual(events[0:2], ["failed-initialize", "failed-close"])
        self.assertEqual(
            events[2:],
            ["next-initialize", "next-list", "next-call", "next-close"],
        )
        self.assertEqual([result["status"] for result in results], ["error", "called"])

    def test_create_specialists_registers_and_routes_all_adobe_capabilities(self):
        module, _ = load_orchestrator()
        specialists = module.create_specialists(Mock())

        for server_name in ADOBE_MCP_CLIENTS:
            with self.subTest(server=server_name):
                specialist = specialists[server_name]
                self.assertEqual(specialist.adobe_server, server_name)

        router = module.EnterpriseAgent("Enterprise Agent", Mock(), specialists)
        self.assertEqual(
            router.get_specialist("show AJO campaigns"),
            specialists["journey-optimizer"],
        )
        self.assertEqual(
            router.get_specialist(
                "browse AEM content read only pages"
            ),
            specialists["aem-content-read-only"],
        )

    def test_adobe_specialist_authenticates_discovers_calls_and_closes_lazily(self):
        module, _ = load_orchestrator()
        events = []

        class FakeClient:
            def initialize(self):
                events.append("initialize")
                return {"result": {}}

            def list_tools(self):
                events.append("tools/list")
                return [
                    {
                        "name": "ajo_campaign_list",
                        "inputSchema": {
                            "properties": {
                                "category": {"type": "string"},
                                "channel": {"type": "string"},
                            }
                        },
                    }
                ]

            def call_tool(self, tool_name, arguments):
                events.append(("tools/call", tool_name, arguments))
                return [{"type": "text", "text": "campaigns"}]

            def close(self):
                events.append("close")

        client = FakeClient()
        specialists = module.create_specialists(Mock())
        specialist = specialists["journey-optimizer"]

        with patch.object(module, "create_adobe_client", return_value=client):
            result = specialist.execute_task(
                "show AJO campaigns",
                {"channel": "email"},
            )

        self.assertEqual(
            events,
            [
                "initialize",
                "tools/list",
                (
                    "tools/call",
                    "ajo_campaign_list",
                    {"category": "MARKETING", "channel": "email"},
                ),
                "close",
            ],
        )
        self.assertEqual(result, [{"type": "text", "text": "campaigns"}])


if __name__ == "__main__":
    unittest.main()