import io
import json
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_client import (
    AEMCloudManagerMCPClient,
    AEMContentMCPClient,
    AEMContentReadOnlyMCPClient,
    ADOBE_MCP_CLIENTS,
    AdobeAnalyticsMCPClient,
    AdobeCommerceAppBuilderMCPClient,
    AdobeExpressDeveloperMCPClient,
    AdobeJourneyOptimizerMCPClient,
    AdobeWorkfrontMCPClient,
    ADOBE_DEMO_CALLS,
    CustomerJourneyAnalyticsMCPClient,
    FireflyCreativeProductionMCPClient,
    ReactAriaMCPClient,
    ReactSpectrumMCPClient,
    SpectrumDesignDataMCPClient,
    WorkfrontFusionMCPClient,
    MCPClient,
    main,
)


class FakeProcess:
    def __init__(self):
        responses = [
            {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {"name": "test"}}},
            {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "sample_tool"}]}},
            {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": "ok"}]}},
        ]
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("".join(json.dumps(item) + "\n" for item in responses))

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


class AdobeMCPClientTests(unittest.TestCase):
    def test_each_adapter_discovers_and_calls_tools(self):
        adapters = [
            AdobeAnalyticsMCPClient,
            AdobeCommerceAppBuilderMCPClient,
            AdobeExpressDeveloperMCPClient,
            AdobeJourneyOptimizerMCPClient,
            AdobeWorkfrontMCPClient,
            AEMCloudManagerMCPClient,
            AEMContentMCPClient,
            AEMContentReadOnlyMCPClient,
            CustomerJourneyAnalyticsMCPClient,
            FireflyCreativeProductionMCPClient,
            ReactAriaMCPClient,
            ReactSpectrumMCPClient,
            SpectrumDesignDataMCPClient,
            WorkfrontFusionMCPClient,
        ]

        for adapter in adapters:
            with self.subTest(adapter=adapter.__name__):
                with patch("mcp_client.subprocess.Popen", return_value=FakeProcess()):
                    client = adapter(server_cmd="configured-mcp-server")
                    self.assertEqual(client.initialize()["result"]["serverInfo"]["name"], "test")
                    self.assertEqual(client.list_tools()[0]["name"], "sample_tool")
                    self.assertEqual(
                        client.call_tool("sample_tool", {"value": 1}),
                        [{"type": "text", "text": "ok"}],
                    )
                    requests = [
                        json.loads(line)
                        for line in client.proc.stdin.getvalue().splitlines()
                    ]
                    self.assertEqual(
                        [request["method"] for request in requests],
                        [
                            "initialize",
                            "notifications/initialized",
                            "tools/list",
                            "tools/call",
                        ],
                    )
                    self.assertEqual(
                        requests[0]["params"]["protocolVersion"], "2025-03-26"
                    )
                    client.close()

    def test_adapters_use_the_documented_server_configuration(self):
        configurations = {
            AdobeAnalyticsMCPClient: "npx -y mcp-remote@latest https://aa-mcp.adobe.io/mcp",
            AdobeExpressDeveloperMCPClient: "npx -y @adobe/express-developer-mcp@latest --yes",
            AdobeJourneyOptimizerMCPClient: (
                "npx -y mcp-remote@latest https://ajo-mcp.adobe.io/mcp --allow-http"
            ),
            AdobeWorkfrontMCPClient: (
                "npx -y mcp-remote@latest "
                "https://mcp.workfront.adobe.com/mcp/v1/workfront"
            ),
            AEMCloudManagerMCPClient: (
                "npx -y mcp-remote@latest "
                "https://mcp.adobeaemcloud.com/adobe/mcp/cloudmanager"
            ),
            AEMContentMCPClient: (
                "npx -y mcp-remote@latest "
                "https://mcp.adobeaemcloud.com/adobe/mcp/content"
            ),
            AEMContentReadOnlyMCPClient: (
                "npx -y mcp-remote@latest "
                "https://mcp.adobeaemcloud.com/adobe/mcp/content-readonly"
            ),
            CustomerJourneyAnalyticsMCPClient: (
                "npx -y mcp-remote@latest https://cja-mcp.adobe.io/mcp"
            ),
            FireflyCreativeProductionMCPClient: (
                "npx -y mcp-remote@latest https://run-workflow.adobe.io/mcp"
            ),
            ReactAriaMCPClient: "npx -y @react-aria/mcp@latest",
            ReactSpectrumMCPClient: "npx -y @react-spectrum/mcp@latest",
            SpectrumDesignDataMCPClient: "npx -y @adobe/spectrum-design-data-mcp",
            WorkfrontFusionMCPClient: (
                "npx -y mcp-remote@latest https://mcp.fusion.adobe.com/mcp"
            ),
        }

        for adapter, expected_command in configurations.items():
            with self.subTest(adapter=adapter.__name__):
                with patch(
                    "mcp_client.subprocess.Popen", return_value=FakeProcess()
                ) as popen:
                    client = adapter()
                    self.assertEqual(popen.call_args.args[0], expected_command)
                    client.close()

    def test_commerce_adapter_accepts_project_configured_command(self):
        with patch("mcp_client.subprocess.Popen", return_value=FakeProcess()) as popen:
            AdobeCommerceAppBuilderMCPClient(server_cmd="commerce-mcp")

        self.assertEqual(popen.call_args.args[0], "commerce-mcp")

    def test_cli_calls_a_tool_for_each_registered_server(self):
        server_names = [
            "adobe-analytics",
            "adobe-commerce",
            "adobe-express",
            "journey-optimizer",
            "workfront",
            "aem-cloud-manager",
            "aem-content",
            "aem-content-read-only",
            "customer-journey-analytics",
            "firefly-creative-production",
            "react-aria",
            "react-spectrum",
            "spectrum-design-data",
            "workfront-fusion",
        ]

        for server_name in server_names:
            with self.subTest(server=server_name):
                arguments = [
                    "mcp_client.py",
                    "--server",
                    server_name,
                    "--tool",
                    "sample_tool",
                    "--arguments",
                    '{"value": 1}',
                ]
                if server_name == "adobe-commerce":
                    arguments.extend(["--command", "commerce-mcp"])

                with (
                    patch("mcp_client.subprocess.Popen", return_value=FakeProcess()),
                    patch("sys.argv", arguments),
                    redirect_stdout(io.StringIO()),
                ):
                    main()

    def test_cli_executes_workflow_through_local_wrapper_server(self):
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
            def __init__(self, server_cmd):
                self.calls = []

            def initialize(self):
                return {"result": {}}

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return [{"type": "text", "text": "workflow complete"}]

            def close(self):
                pass

        client = FakeClient("local-wrapper")
        with (
            patch("mcp_client.MCPClient", return_value=client),
            patch(
                "sys.argv",
                ["mcp_client.py", "--workflow", json.dumps(workflow)],
            ),
            redirect_stdout(io.StringIO()),
        ):
            main()

        self.assertEqual(
            client.calls,
            [("run_workflow", workflow)],
        )

    def test_cli_runs_marketer_demo_through_local_wrapper_server(self):
        class FakeClient:
            def __init__(self, server_cmd):
                self.calls = []

            def initialize(self):
                return {"result": {}}

            def call_tool(self, tool_name, arguments):
                self.calls.append((tool_name, arguments))
                return [{"type": "text", "text": "campaign report"}]

            def close(self):
                pass

        client = FakeClient("local-wrapper")
        with (
            patch("mcp_client.MCPClient", return_value=client),
            patch(
                "sys.argv",
                ["mcp_client.py", "--marketer-demo", "--channel", "sms"],
            ),
            redirect_stdout(io.StringIO()),
        ):
            main()

        self.assertEqual(
            client.calls,
            [("demo_marketer_campaign_workflow", {"channel": "sms"})],
        )

    def test_cli_discovers_tools_from_all_registered_servers(self):
        with (
            patch("mcp_client.subprocess.Popen", return_value=FakeProcess()) as popen,
            patch(
                "sys.argv",
                ["mcp_client.py", "--all-servers", "--command", "commerce-mcp"],
            ),
            redirect_stdout(io.StringIO()),
        ):
            main()

        self.assertEqual(popen.call_count, len(ADOBE_MCP_CLIENTS))

    def test_adobe_demo_calls_each_configured_tool_and_closes_each_client(self):
        instances = {}
        adapter_classes = {}

        for server_name, demo_call in ADOBE_DEMO_CALLS.items():
            class FakeAdapter:
                def __init__(self, server_cmd=None, _server_name=server_name):
                    self.server_cmd = server_cmd
                    self.calls = []
                    self.closed = False
                    instances[_server_name] = self

                def initialize(self, _server_name=server_name):
                    return {"result": {"serverInfo": {"name": _server_name}}}

                def list_tools(self, _demo_call=demo_call):
                    input_arguments = _demo_call["arguments"]
                    return [
                        {
                            "name": _demo_call["tool_name"],
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    name: {"type": "string"}
                                    for name in input_arguments
                                },
                                "required": list(input_arguments),
                            },
                        }
                    ]

                def call_tool(self, tool_name, arguments):
                    self.calls.append((tool_name, arguments))
                    return [{"type": "text", "text": "demo result"}]

                def close(self):
                    self.closed = True

            adapter_classes[server_name] = FakeAdapter

        with (
            patch.dict("mcp_client.ADOBE_MCP_CLIENTS", adapter_classes, clear=True),
            redirect_stdout(io.StringIO()),
        ):
            results = MCPClient.demo_adobe_clients(commerce_command="commerce-mcp")

        self.assertEqual(set(instances), set(ADOBE_DEMO_CALLS))
        self.assertTrue(all(instance.closed for instance in instances.values()))
        for server_name, demo_call in ADOBE_DEMO_CALLS.items():
            with self.subTest(server=server_name):
                self.assertEqual(
                    instances[server_name].calls,
                    [(demo_call["tool_name"], demo_call["arguments"])],
                )
        self.assertTrue(all(result["status"] == "called" for result in results))

    def test_adobe_demo_continues_after_a_server_call_fails(self):
        instances = {}
        adapter_classes = {}

        for server_name, demo_call in ADOBE_DEMO_CALLS.items():
            class FakeAdapter:
                def __init__(self, server_cmd=None, _server_name=server_name):
                    self.calls = []
                    self.closed = False
                    instances[_server_name] = self

                def initialize(self):
                    return {"result": {}}

                def list_tools(self, _demo_call=demo_call):
                    input_arguments = _demo_call["arguments"]
                    return [
                        {
                            "name": _demo_call["tool_name"],
                            "inputSchema": {
                                "properties": {
                                    name: {"type": "string"}
                                    for name in input_arguments
                                },
                                "required": list(input_arguments),
                            },
                        }
                    ]

                def call_tool(self, tool_name, arguments, _server_name=server_name):
                    self.calls.append((tool_name, arguments))
                    if _server_name == "adobe-analytics":
                        raise RuntimeError("offline")
                    return []

                def close(self):
                    self.closed = True

            adapter_classes[server_name] = FakeAdapter

        with (
            patch.dict("mcp_client.ADOBE_MCP_CLIENTS", adapter_classes, clear=True),
            redirect_stdout(io.StringIO()),
        ):
            results = MCPClient.demo_adobe_clients(commerce_command="commerce-mcp")

        self.assertEqual(results[0]["status"], "error")
        self.assertTrue(all(instance.closed for instance in instances.values()))
        self.assertEqual(len(instances), len(ADOBE_DEMO_CALLS))

    def test_demo_can_include_adobe_clients(self):
        client = object.__new__(MCPClient)
        client.initialize = lambda: {"result": {}}
        client.list_tools = lambda: []
        client.call_tool = lambda tool_name, arguments: []

        with (
            patch.object(MCPClient, "demo_adobe_clients") as adobe_demo,
            redirect_stdout(io.StringIO()),
        ):
            client.demo(include_adobe=True, commerce_command="commerce-mcp")

        adobe_demo.assert_called_once_with("commerce-mcp")


if __name__ == "__main__":
    unittest.main()