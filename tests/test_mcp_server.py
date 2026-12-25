# Purpose: Verify the demo server follows the MCP JSON-RPC client lifecycle.

import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_server import MCPServer, main


class MCPServerTests(unittest.TestCase):
    def test_initialize_notification_list_and_call_follow_mcp_protocol(self):
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "hr_create_account",
                    "arguments": {"name": "Alice", "dept": "Engineering"},
                },
            },
        ]
        stdout = io.StringIO()

        with (
            patch("sys.stdin", io.StringIO("\n".join(map(json.dumps, requests)) + "\n")),
            patch("sys.stdout", stdout),
        ):
            main()

        responses = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual([response["id"] for response in responses], [1, 2, 3])
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("tools", responses[0]["result"]["capabilities"])
        self.assertEqual(responses[1]["result"]["tools"][0]["name"], "calculate_sum")
        self.assertEqual(
            responses[2]["result"]["content"],
            [{"type": "text", "text": "Account created for Alice in Engineering"}],
        )

    def test_lists_a_wrapper_for_each_adobe_server_and_workflows(self):
        server = MCPServer()

        tools = server.list_tools()["tools"]
        names = {tool["name"] for tool in tools}

        self.assertEqual(len(server.adobe_server_tools), 14)
        self.assertTrue(set(server.adobe_server_tools).issubset(names))
        self.assertIn("run_workflow", names)
        server.close()

    def test_wrapper_lazily_creates_and_calls_only_selected_adapter(self):
        created = []

        class FakeAdapter:
            def __init__(self, server_cmd=None):
                created.append(server_cmd)
                self.calls = []

            def initialize(self):
                return {"result": {"serverInfo": {"name": "fake"}}}

            def list_tools(self):
                return [{"name": "sample_tool"}]

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return [{"type": "text", "text": "done"}]

            def close(self):
                pass

        server = MCPServer(client_classes={"adobe-analytics": FakeAdapter})
        self.assertEqual(created, [])

        result = server.call_tool(
            "adobe_analytics_call",
            {"tool_name": "sample_tool", "arguments": {"query": "pages"}},
        )

        self.assertEqual(created, [None])
        self.assertEqual(
            result["content"], [{"type": "text", "text": "done"}]
        )
        self.assertEqual(
            server.clients["adobe-analytics"].calls,
            [("sample_tool", {"query": "pages"})],
        )
        server.close()

    def test_commerce_adapter_uses_configured_command(self):
        commands = []

        class FakeAdapter:
            def __init__(self, server_cmd=None):
                commands.append(server_cmd)

            def initialize(self):
                return {}

            def list_tools(self):
                return [{"name": "aio-app-dev"}]

            def call_tool(self, tool_name, arguments):
                return []

            def close(self):
                pass

        server = MCPServer(client_classes={"adobe-commerce": FakeAdapter})
        with patch.dict("os.environ", {"ADOBE_MCP_COMMAND_ADOBE_COMMERCE": "aio-mcp"}):
            server.call_tool(
                "adobe_commerce_call",
                {"tool_name": "aio-app-dev", "arguments": {}},
            )

        self.assertEqual(commands, ["aio-mcp"])
        server.close()

    def test_workflow_passes_prior_step_result_to_next_arguments(self):
        class FakeAdapter:
            def __init__(self, tool_name):
                self.tool_name = tool_name
                self.calls = []

            def initialize(self):
                return {}

            def list_tools(self):
                return [{"name": self.tool_name}]

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                if self.tool_name == "findCompanies":
                    return [{"type": "text", "text": '{"globalCompanyId":"company-1"}'}]
                return [{"type": "text", "text": "report complete"}]

            def close(self):
                pass

        analytics_client = FakeAdapter("findCompanies")
        report_client = FakeAdapter("runReport")
        server = MCPServer(
            clients={
                "adobe-analytics": analytics_client,
                "customer-journey-analytics": report_client,
            }
        )

        response = server.call_tool(
            "run_workflow",
            {
                "steps": [
                    {
                        "id": "company",
                        "server": "adobe-analytics",
                        "tool_name": "findCompanies",
                        "arguments": {},
                    },
                    {
                        "id": "report",
                        "server": "customer-journey-analytics",
                        "tool_name": "runReport",
                        "arguments": {
                            "companyContext": {"$from_step": "company"}
                        },
                    },
                ]
            },
        )

        self.assertEqual(
            report_client.calls,
            [
                (
                    "runReport",
                    {
                        "companyContext": [
                            {
                                "type": "text",
                                "text": '{"globalCompanyId":"company-1"}',
                            }
                        ]
                    },
                )
            ],
        )
        workflow_result = json.loads(response["content"][0]["text"])
        self.assertEqual([step["id"] for step in workflow_result], ["company", "report"])
        server.close()

    def test_marketer_demo_lists_campaigns_then_passes_id_to_campaign_get(self):
        class FakeAJOClient:
            def __init__(self):
                self.calls = []

            def list_tools(self):
                return [
                    {
                        "name": "ajo_campaign_list",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "category": {"type": "string"},
                                "channel": {
                                    "type": "string",
                                    "enum": ["email", "sms", "push"],
                                },
                            },
                        },
                    },
                    {
                        "name": "ajo_campaign_get",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "campaignId": {"type": "string"},
                            },
                            "required": ["campaignId"],
                        },
                    },
                ]

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                if tool_name == "ajo_campaign_list":
                    return [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "campaigns": [
                                        {"id": "campaign-42", "name": "Spring launch"}
                                    ]
                                }
                            ),
                        }
                    ]
                return [{"type": "text", "text": "Campaign details"}]

            def close(self):
                pass

        client = FakeAJOClient()
        server = MCPServer(clients={"journey-optimizer": client})

        response = server.call_tool(
            "demo_marketer_campaign_workflow",
            {"channel": "email"},
        )

        self.assertEqual(
            client.calls,
            [
                (
                    "ajo_campaign_list",
                    {"category": "MARKETING", "channel": "email"},
                ),
                (
                    "ajo_campaign_get",
                    {"campaignId": "campaign-42"},
                ),
            ],
        )
        workflow = json.loads(response["content"][0]["text"])
        self.assertEqual(workflow["selected_campaign_id"], "campaign-42")
        self.assertEqual(
            [step["tool_name"] for step in workflow["steps"]],
            ["ajo_campaign_list", "ajo_campaign_get"],
        )
        server.close()

    def test_marketer_demo_fails_if_campaign_list_has_no_campaign_id(self):
        class FakeAJOClient:
            def list_tools(self):
                return [
                    {"name": "ajo_campaign_list", "inputSchema": {"properties": {}}},
                    {
                        "name": "ajo_campaign_get",
                        "inputSchema": {
                            "properties": {"campaignId": {"type": "string"}},
                            "required": ["campaignId"],
                        },
                    },
                ]

            def call_tool(self, tool_name, arguments):
                return [{"type": "text", "text": "No campaigns found."}]

            def close(self):
                pass

        server = MCPServer(clients={"journey-optimizer": FakeAJOClient()})

        with self.assertRaisesRegex(ValueError, "campaign ID"):
            server.demo_marketer_campaign_workflow({})

        server.close()


if __name__ == "__main__":
    unittest.main()