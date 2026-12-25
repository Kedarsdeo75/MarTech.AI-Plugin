# mcp_client.py
# Minimal MCP Client

import argparse
import json
import os
import subprocess
import sys


class MCPClient:
    def __init__(self, server_cmd):
        """Start the MCP server process."""
        self.proc = subprocess.Popen(
            server_cmd,
            shell=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.request_id = 1

    def send_request(self, method, params=None):
        """Send a JSON-RPC request to the server."""
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
        }

        if params is not None:
            request["params"] = params

        self.request_id += 1

        # Send request
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()

        # Receive response
        response = self.proc.stdout.readline()

        if not response:
            raise RuntimeError("No response received from MCP server.")

        return json.loads(response)

    def initialize(self):
        return self.send_request("initialize")

    def list_tools(self):
        response = self.send_request("tools/list")
        return response["result"]["tools"]

    def call_tool(self, tool_name, arguments):
        response = self.send_request(
            "tools/call",
            {
                "name": tool_name,
                "arguments": arguments,
            },
        )
        return response["result"]["content"]

    def close(self):
        """Terminate the server process."""
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=5)

    def demo(self, include_adobe=False, commerce_command=None):
        print("=" * 50)
        print("MCP Client Demo")
        print("=" * 50)

        # Initialize
        print("\nInitializing server...")
        init = self.initialize()
        print(json.dumps(init, indent=2))

        # List tools
        print("\nAvailable Tools:")
        tools = self.list_tools()

        for tool in tools:
            print(f" - {tool['name']}: {tool['description']}")

        # Call calculate_sum
        print("\nCalling calculate_sum(5, 3)...")
        result = self.call_tool(
            "calculate_sum",
            {
                "a": 5,
                "b": 3,
            },
        )
        print("Result:", result)

        if include_adobe:
            self.demo_adobe_clients(commerce_command)

    @staticmethod
    def _validate_demo_call(tool, arguments):
        schema = tool.get("inputSchema", {})
        properties = schema.get("properties", {})
        missing = [name for name in schema.get("required", []) if name not in arguments]
        unknown = [name for name in arguments if name not in properties]
        if missing:
            raise ValueError(f"Missing required demo arguments: {', '.join(missing)}")
        if unknown:
            raise ValueError(f"Unsupported demo arguments: {', '.join(unknown)}")

        for name, value in arguments.items():
            property_schema = properties[name]
            allowed_values = property_schema.get("enum")
            if allowed_values and value not in allowed_values:
                raise ValueError(
                    f"Demo value for {name} is not in the server's allowed values."
                )

    @staticmethod
    def demo_adobe_clients(commerce_command=None):
        results = []
        for server_name, client_class in ADOBE_MCP_CLIENTS.items():
            client = None
            result = {"server": server_name}
            demo_call = ADOBE_DEMO_CALLS.get(server_name)
            try:
                if demo_call is None:
                    raise ValueError("No documented read-only demo call is configured.")

                server_command = (
                    commerce_command if server_name == "adobe-commerce" else None
                )
                if server_name == "adobe-commerce" and server_command is None:
                    server_command = os.environ.get(
                        "ADOBE_MCP_COMMAND_ADOBE_COMMERCE"
                    )
                if server_name == "adobe-commerce" and server_command is None:
                    raise ValueError(
                        "Set ADOBE_MCP_COMMAND_ADOBE_COMMERCE or pass a Commerce command."
                    )

                client = client_class(server_cmd=server_command)
                initialize_response = client.initialize()
                if "error" in initialize_response:
                    raise RuntimeError(
                        initialize_response["error"].get("message", "Initialize failed.")
                    )

                tools = client.list_tools()
                tool = next(
                    (
                        item
                        for item in tools
                        if item.get("name") == demo_call["tool_name"]
                    ),
                    None,
                )
                if tool is None:
                    raise ValueError(
                        f"Read-only demo tool {demo_call['tool_name']!r} is unavailable."
                    )

                if tool.get("annotations", {}).get("readOnlyHint") is False:
                    raise ValueError("The configured demo tool is not read-only.")

                arguments = dict(demo_call["arguments"])
                MCPClient._validate_demo_call(tool, arguments)
                output = client.call_tool(demo_call["tool_name"], arguments)
                result.update(
                    {
                        "status": "called",
                        "tool": demo_call["tool_name"],
                        "arguments": arguments,
                        "result": output,
                    }
                )
            except Exception as error:
                result.update({"status": "error", "reason": str(error)})
            finally:
                if client is not None:
                    try:
                        client.close()
                    except Exception as error:
                        if result.get("status") == "called":
                            result["status"] = "error"
                            result["reason"] = f"Failed to close client: {error}"

            print(f"\n{server_name}: {result['status']}")
            if result["status"] == "called":
                print(f"Tool: {result['tool']}")
                print("Result:", json.dumps(result["result"], indent=2))
            else:
                print("Reason:", result["reason"])
            results.append(result)

        return results

        # Call fetch_weather
        print("\nCalling fetch_weather('London')...")
        result = self.call_tool(
            "fetch_weather",
            {
                "city": "London",
            },
        )
        print("Result:", result)


class AdobeMCPClient(MCPClient):
    default_server_cmd = None

    def __init__(self, server_cmd=None):
        command = server_cmd if server_cmd is not None else self.default_server_cmd
        if command is None:
            raise ValueError("A configured MCP server command is required.")
        super().__init__(command)

    def initialize(self):
        response = self.send_request(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {
                    "name": "MarTech.AI Plugin",
                    "version": "1.0.0",
                },
            },
        )
        self.send_notification("notifications/initialized")
        return response

    def send_notification(self, method, params=None):
        notification = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params is not None:
            notification["params"] = params
        self.proc.stdin.write(json.dumps(notification) + "\n")
        self.proc.stdin.flush()


class AdobeAnalyticsMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y mcp-remote@latest https://aa-mcp.adobe.io/mcp"


class AdobeCommerceAppBuilderMCPClient(AdobeMCPClient):
    pass


class AdobeExpressDeveloperMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y @adobe/express-developer-mcp@latest --yes"


class AdobeJourneyOptimizerMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest https://ajo-mcp.adobe.io/mcp --allow-http"
    )


class AdobeWorkfrontMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest "
        "https://mcp.workfront.adobe.com/mcp/v1/workfront"
    )


class AEMCloudManagerMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest "
        "https://mcp.adobeaemcloud.com/adobe/mcp/cloudmanager"
    )


class AEMContentMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest "
        "https://mcp.adobeaemcloud.com/adobe/mcp/content"
    )


class AEMContentReadOnlyMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest "
        "https://mcp.adobeaemcloud.com/adobe/mcp/content-readonly"
    )


class CustomerJourneyAnalyticsMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y mcp-remote@latest https://cja-mcp.adobe.io/mcp"


class FireflyCreativeProductionMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest https://run-workflow.adobe.io/mcp"
    )


class ReactAriaMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y @react-aria/mcp@latest"


class ReactSpectrumMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y @react-spectrum/mcp@latest"


class SpectrumDesignDataMCPClient(AdobeMCPClient):
    default_server_cmd = "npx -y @adobe/spectrum-design-data-mcp"


class WorkfrontFusionMCPClient(AdobeMCPClient):
    default_server_cmd = (
        "npx -y mcp-remote@latest https://mcp.fusion.adobe.com/mcp"
    )


ADOBE_MCP_CLIENTS = {
    "adobe-analytics": AdobeAnalyticsMCPClient,
    "adobe-commerce": AdobeCommerceAppBuilderMCPClient,
    "adobe-express": AdobeExpressDeveloperMCPClient,
    "journey-optimizer": AdobeJourneyOptimizerMCPClient,
    "workfront": AdobeWorkfrontMCPClient,
    "aem-cloud-manager": AEMCloudManagerMCPClient,
    "aem-content": AEMContentMCPClient,
    "aem-content-read-only": AEMContentReadOnlyMCPClient,
    "customer-journey-analytics": CustomerJourneyAnalyticsMCPClient,
    "firefly-creative-production": FireflyCreativeProductionMCPClient,
    "react-aria": ReactAriaMCPClient,
    "react-spectrum": ReactSpectrumMCPClient,
    "spectrum-design-data": SpectrumDesignDataMCPClient,
    "workfront-fusion": WorkfrontFusionMCPClient,
}


ADOBE_DEMO_CALLS = {
    "adobe-analytics": {"tool_name": "findCompanies", "arguments": {}},
    "adobe-commerce": {
        "tool_name": "aio-configure-global",
        "arguments": {"action": "list"},
    },
    "adobe-express": {
        "tool_name": "get_relevant_documentations",
        "arguments": {"query": "Getting started with Adobe Express add-ons"},
    },
    "journey-optimizer": {
        "tool_name": "ajo_campaign_list",
        "arguments": {"category": "MARKETING", "channel": "email"},
    },
    "workfront": {"tool_name": "insights_get_current_user", "arguments": {}},
    "aem-cloud-manager": {
        "tool_name": "manage_programs",
        "arguments": {"action": "list"},
    },
    "aem-content": {
        "tool_name": "get-all-aem-author-environments",
        "arguments": {},
    },
    "aem-content-read-only": {
        "tool_name": "get-all-aem-author-environments",
        "arguments": {},
    },
    "customer-journey-analytics": {"tool_name": "findDataViews", "arguments": {}},
    "firefly-creative-production": {"tool_name": "generate_curl", "arguments": {}},
    "react-aria": {"tool_name": "list_react_aria_pages", "arguments": {}},
    "react-spectrum": {"tool_name": "list_s2_pages", "arguments": {}},
    "spectrum-design-data": {"tool_name": "list-components", "arguments": {}},
    "workfront-fusion": {"tool_name": "fusion_orgs_list", "arguments": {}},
}


def main():
    parser = argparse.ArgumentParser(description="Connect to an MCP server.")
    parser.add_argument(
        "--all-servers",
        action="store_true",
        help="Call one configured read-only demo tool on each Adobe MCP server.",
    )
    parser.add_argument("--server", choices=ADOBE_MCP_CLIENTS)
    parser.add_argument("--tool", help="Tool name to call after listing tools.")
    parser.add_argument(
        "--arguments",
        type=json.loads,
        default={},
        help="JSON object passed to the selected tool.",
    )
    parser.add_argument(
        "--command",
        help="Override the server command, or configure Commerce during discovery.",
    )
    parser.add_argument(
        "--workflow",
        type=json.loads,
        help="Run an ordered workflow JSON object through the local wrapper server.",
    )
    parser.add_argument(
        "--marketer-demo",
        action="store_true",
        help="Run the read-only AJO campaign-list to campaign-details demo.",
    )
    parser.add_argument(
        "--channel",
        choices=["email", "sms", "push", "directMail"],
        default="email",
        help="Channel for --marketer-demo.",
    )
    args = parser.parse_args()

    if not isinstance(args.arguments, dict):
        parser.error("--arguments must be a JSON object.")

    local_modes = args.workflow is not None or args.marketer_demo
    if args.all_servers and (args.server or args.tool or local_modes):
        parser.error("--all-servers cannot be combined with per-server or workflow options.")
    if local_modes and (args.server or args.tool):
        parser.error("--workflow and --marketer-demo use the local wrapper server.")
    if args.workflow is not None and args.marketer_demo:
        parser.error("--workflow and --marketer-demo cannot be combined.")
    if args.workflow is not None and (
        not isinstance(args.workflow, dict)
        or not isinstance(args.workflow.get("steps"), list)
    ):
        parser.error("--workflow must be a JSON object containing a steps list.")
    if args.command is not None and not (args.server or args.all_servers):
        parser.error("--command requires --server or --all-servers.")

    if args.all_servers:
        MCPClient.demo_adobe_clients(args.command)
        return

    if local_modes:
        server_path = os.path.join(os.path.dirname(__file__), "mcp_server.py")
        client = MCPClient(f'"{sys.executable}" "{server_path}"')
        try:
            client.initialize()
            tool_name = (
                "demo_marketer_campaign_workflow"
                if args.marketer_demo
                else "run_workflow"
            )
            tool_arguments = (
                {"channel": args.channel}
                if args.marketer_demo
                else args.workflow
            )
            result = client.call_tool(tool_name, tool_arguments)
            print(json.dumps(result, indent=2))
        finally:
            client.close()
        return

    if args.server is None:
        server_path = os.path.join(os.path.dirname(__file__), "mcp_server.py")
        client = MCPClient(f'"{sys.executable}" "{server_path}"')
        try:
            client.demo()
        finally:
            client.close()
        return

    client_class = ADOBE_MCP_CLIENTS[args.server]
    if args.server == "adobe-commerce" and args.command is None:
        parser.error(
            "Adobe Commerce requires --command from its configured AIO MCP setup."
        )

    client = client_class(server_cmd=args.command)
    try:
        print(json.dumps(client.initialize(), indent=2))
        tools = client.list_tools()
        print("Available Tools:")
        for tool in tools:
            print(f" - {tool['name']}: {tool.get('description', '')}")
        if args.tool:
            result = client.call_tool(args.tool, args.arguments)
            print("Result:", json.dumps(result, indent=2))
    finally:
        client.close()


if __name__ == "__main__":
    main()