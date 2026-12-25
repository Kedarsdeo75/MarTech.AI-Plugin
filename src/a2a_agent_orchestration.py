import argparse
import json
import os
import re
import sys

from mcp_client import ADOBE_DEMO_CALLS, ADOBE_MCP_CLIENTS, MCPClient


ADOBE_SPECIALIST_KEYWORDS = {
    "adobe-analytics": (
        "adobe analytics",
        "report suite",
        "findcompanies",
        "findreportsuites",
    ),
    "adobe-commerce": (
        "adobe commerce",
        "app builder",
        "aio",
        "aio-configure-global",
    ),
    "adobe-express": (
        "adobe express",
        "express add-on",
        "get relevant documentations",
    ),
    "journey-optimizer": (
        "journey optimizer",
        "ajo",
        "ajo campaign",
        "ajo journey",
        "ajo_campaign_list",
        "ajo_journey_list",
    ),
    "workfront": (
        "adobe workfront",
        "workfront insights",
        "insights_get_current_user",
    ),
    "aem-cloud-manager": (
        "aem cloud manager",
        "cloud manager",
        "manage programs",
    ),
    "aem-content": (
        "aem content",
        "aem pages",
        "content fragments",
        "get-aem-pages",
    ),
    "aem-content-read-only": (
        "aem content read only",
        "aem read only",
        "read only aem",
    ),
    "customer-journey-analytics": (
        "customer journey analytics",
        "cja",
        "data views",
        "finddataviews",
    ),
    "firefly-creative-production": (
        "firefly creative production",
        "firefly",
        "generate_curl",
    ),
    "react-aria": (
        "react aria",
        "react aria docs",
        "list_react_aria_pages",
    ),
    "react-spectrum": (
        "react spectrum",
        "spectrum s2 docs",
        "list_s2_pages",
    ),
    "spectrum-design-data": (
        "spectrum design data",
        "design tokens",
        "spectrum components",
        "list-components",
    ),
    "workfront-fusion": (
        "workfront fusion",
        "fusion scenarios",
        "fusion organizations",
        "fusion_orgs_list",
    ),
}


class EnterpriseAgent:

    def __init__(
        self,
        name,
        mcp_client,
        specialists=None,
        unavailable_servers=None,
        adobe_server=None,
        adobe_command=None,
        adobe_keywords=(),
    ):
        self.name = name
        self.client = mcp_client
        self.specialists = specialists or {}
        self.unavailable_servers = unavailable_servers or {}
        self.adobe_server = adobe_server
        self.adobe_command = adobe_command
        self.adobe_keywords = adobe_keywords

    def execute_task(self, task, context):

        print(f"\n[{self.name}] Received task: {task}")

        if self.adobe_server is not None:
            return self.execute_adobe_task(task, context)

        if isinstance(self.client, dict):
            return self.execute_task_across_servers(task, context)

        tools = self.client.list_tools()

        for tool in tools:

            if tool["name"] == task:

                print(f"[{self.name}] Using MCP Tool -> {tool['name']}")

                result = self.client.call_tool(
                    tool["name"],
                    context,
                )

                print(f"[{self.name}] Result: {result}")

                return result

        specialist = self.get_specialist(task)

        if specialist is None:
            raise Exception(f"No specialist found for {task}")

        print(f"[{self.name}] Delegating to {specialist.name}")

        return specialist.execute_task(task, context)

    def execute_task_across_servers(self, task, context):
        outcomes = []
        for server in ADOBE_MCP_CLIENTS:
            client = self.client.get(server)
            if client is None:
                reason = self.unavailable_servers.get(server, "No client configured.")
                outcome = {"server": server, "status": "error", "reason": reason}
                print(f"[{server}] Error: {reason}")
                outcomes.append(outcome)
                continue

            try:
                tools = client.list_tools()
            except Exception as error:
                outcome = {"server": server, "status": "error", "reason": str(error)}
                print(f"[{server}] Error: {error}")
                outcomes.append(outcome)
                continue

            matching_tool = next(
                (tool for tool in tools if tool["name"] == task),
                None,
            )
            if matching_tool is None:
                outcome = {
                    "server": server,
                    "status": "skipped",
                    "reason": f"No exact tool match for {task}.",
                }
                print(f"[{server}] Skipped: no exact tool match for {task}.")
                outcomes.append(outcome)
                continue

            try:
                result = client.call_tool(matching_tool["name"], context)
            except Exception as error:
                outcome = {"server": server, "status": "error", "reason": str(error)}
                print(f"[{server}] Error: {error}")
            else:
                outcome = {"server": server, "status": "called", "result": result}
                print(f"[{server}] Result: {result}")
            outcomes.append(outcome)

        return outcomes

    def execute_adobe_task(self, task, context):
        demo_call = ADOBE_DEMO_CALLS[self.adobe_server]
        client = None
        try:
            client = create_adobe_client(self.adobe_server, self.adobe_command)
            initialize_response = client.initialize()
            if not isinstance(initialize_response, dict) or "error" in initialize_response:
                error = initialize_response.get("error", {}) if isinstance(initialize_response, dict) else {}
                raise RuntimeError(error.get("message", "MCP authentication/initialize failed."))

            tools = client.list_tools()
            normalized_task = normalize_task(task)
            tool = next(
                (
                    item for item in tools
                    if normalize_task(item.get("name", "")) == normalized_task
                ),
                None,
            )
            if tool is None:
                tool = next(
                    (
                        item for item in tools
                        if item.get("name") == demo_call["tool_name"]
                    ),
                    None,
                )
            if tool is None:
                raise ValueError(
                    f"No matching tool or configured demo tool is available on "
                    f"{self.adobe_server}."
                )
            if tool.get("annotations", {}).get("readOnlyHint") is False:
                raise ValueError("The selected Adobe specialist tool is not read-only.")

            arguments = dict(context or {})
            if tool["name"] == demo_call["tool_name"]:
                arguments = {**demo_call["arguments"], **arguments}
            MCPClient._validate_demo_call(tool, arguments)
            result = client.call_tool(tool["name"], arguments)
            print(f"[{self.name}] Called {tool['name']} on {self.adobe_server}.")
            print(f"[{self.name}] Result: {result}")
            return result
        finally:
            if client is not None:
                client.close()

    def get_specialist(self, task):
        prefix = task.split("_")[0]
        if prefix in self.specialists:
            return self.specialists[prefix]

        normalized_task = normalize_task(task)
        matches = []
        for specialist in self.specialists.values():
            if specialist.adobe_server is None:
                continue
            for keyword in specialist.adobe_keywords:
                normalized_keyword = normalize_task(keyword)
                if re.search(
                    rf"(?<!\w){re.escape(normalized_keyword)}(?!\w)",
                    normalized_task,
                ):
                    matches.append((len(normalized_keyword), specialist))

        if not matches:
            return None
        longest_match = max(length for length, _ in matches)
        selected = {
            specialist.adobe_server
            for length, specialist in matches
            if length == longest_match
        }
        if len(selected) > 1:
            raise ValueError(
                f"Task keyword is ambiguous across Adobe specialists: {task!r}."
            )
        return next(
            specialist
            for length, specialist in matches
            if length == longest_match
        )


def normalize_task(value):
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def create_client(server=None, command=None):
    if server is None:
        server_path = os.path.join(os.path.dirname(__file__), "mcp_server.py")
        return MCPClient(f'"{sys.executable}" "{server_path}"')

    return create_adobe_client(server, command)


def create_adobe_client(server, command=None):
    client_class = ADOBE_MCP_CLIENTS[server]
    server_command = command if server == "adobe-commerce" else None
    if server == "adobe-commerce" and server_command is None:
        server_command = os.environ.get("ADOBE_MCP_COMMAND_ADOBE_COMMERCE")
        if not server_command:
            raise ValueError(
                "Set ADOBE_MCP_COMMAND_ADOBE_COMMERCE or provide the configured AIO command."
            )
    return client_class(server_cmd=server_command)


def create_adobe_clients(commerce_command=None):
    clients = {}
    unavailable_servers = {}
    for server, client_class in ADOBE_MCP_CLIENTS.items():
        server_command = commerce_command if server == "adobe-commerce" else None
        if server == "adobe-commerce" and server_command is None:
            server_command = os.environ.get("ADOBE_MCP_COMMAND_ADOBE_COMMERCE")
            if not server_command:
                unavailable_servers[server] = (
                    "Set ADOBE_MCP_COMMAND_ADOBE_COMMERCE to the configured AIO command."
                )
                continue

        client = None
        try:
            client = client_class(server_cmd=server_command)
            response = client.initialize()
            if "error" in response:
                raise RuntimeError(
                    response["error"].get("message", "MCP initialize failed.")
                )
            clients[server] = client
        except Exception as error:
            if client is not None:
                client.close()
            unavailable_servers[server] = str(error)

    return clients, unavailable_servers


def close_adobe_clients(clients):
    for client in clients.values():
        client.close()


def create_specialists(client, unavailable_servers=None, commerce_command=None):
    specialists = {
        "hr": EnterpriseAgent(
            "HR Agent", client, unavailable_servers=unavailable_servers
        ),
        "finance": EnterpriseAgent(
            "Finance Agent", client, unavailable_servers=unavailable_servers
        ),
        "tax": EnterpriseAgent(
            "Tax Agent", client, unavailable_servers=unavailable_servers
        ),
    }
    for server, keywords in ADOBE_SPECIALIST_KEYWORDS.items():
        specialists[server] = EnterpriseAgent(
            f"{server.replace('-', ' ').title()} Specialist",
            None,
            specialists=specialists,
            unavailable_servers=unavailable_servers,
            adobe_server=server,
            adobe_command=commerce_command,
            adobe_keywords=keywords,
        )
    return specialists


def enterprise_workflow(client=None, all_servers=False, command=None):
    if all_servers:
        return _run_enterprise_workflow(
            None,
            all_servers=True,
            commerce_command=command,
        )

    if client is not None:
        return _run_enterprise_workflow(client)

    client = create_client()
    try:
        client.initialize()
        return _run_enterprise_workflow(client)
    finally:
        client.close()


def _run_enterprise_workflow(
    client,
    unavailable_servers=None,
    all_servers=False,
    commerce_command=None,
):
    if all_servers:
        return _run_adobe_server_workflow(commerce_command)

    print("=" * 60)
    print("Enterprise Agent-to-Agent Orchestration Demo")
    print("=" * 60)

    specialists = create_specialists(client, unavailable_servers)

    print("\nStep 1")

    specialists["hr"].execute_task(
        "hr_create_account",
        {
            "name": "Alice",
            "dept": "Engineering",
        },
    )

    print("\nStep 2")

    specialists["finance"].execute_task(
        "finance_setup_salary",
        {
            "employee_id": "EMP001",
            "salary": 120000,
        },
    )

    print("\nStep 3")

    specialists["tax"].execute_task(
        "tax_generate_forms",
        {
            "employee_id": "EMP001",
        },
    )

    print("\nWorkflow Completed Successfully")


def _run_adobe_server_workflow(commerce_command=None):
    print("=" * 60)
    print("Sequential Adobe MCP Authentication and Demo")
    print("=" * 60)

    results = []
    for server_name in ADOBE_MCP_CLIENTS:
        client = None
        demo_call = ADOBE_DEMO_CALLS.get(server_name)
        result = {"server": server_name}
        print(f"\n[{server_name}] Connecting and authenticating...")
        try:
            if demo_call is None:
                raise ValueError("No documented read-only demo call is configured.")

            client = create_adobe_client(server_name, commerce_command)
            initialize_response = client.initialize()
            if not isinstance(initialize_response, dict) or "error" in initialize_response:
                error = initialize_response.get("error", {}) if isinstance(initialize_response, dict) else {}
                raise RuntimeError(error.get("message", "MCP authentication/initialize failed."))

            tools = client.list_tools()
            tool = next(
                (item for item in tools if item.get("name") == demo_call["tool_name"]),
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
            print(f"[{server_name}] Authenticated; called {demo_call['tool_name']}.")
            print("Result:", json.dumps(output, indent=2))
        except Exception as error:
            result.update({"status": "error", "reason": str(error)})
            print(f"[{server_name}] Error: {error}")
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception as error:
                    if result.get("status") == "called":
                        result["status"] = "error"
                        result["reason"] = f"Failed to close authenticated client: {error}"
                        print(f"[{server_name}] Cleanup error: {error}")
        results.append(result)

    print("\nAdobe MCP demo completed.")
    return results


def run_complete_demo(commerce_command=None, channel="email"):
    server_results = _run_adobe_server_workflow(commerce_command)
    client = create_client()
    marketer_result = None
    try:
        initialize_response = client.initialize()
        if not isinstance(initialize_response, dict) or "error" in initialize_response:
            error = initialize_response.get("error", {}) if isinstance(initialize_response, dict) else {}
            raise RuntimeError(error.get("message", "Local wrapper initialize failed."))

        marketer_result = client.call_tool(
            "demo_marketer_campaign_workflow",
            {"channel": channel},
        )
        print(f"\nAJO marketer campaign workflow ({channel}):")
        print(json.dumps(marketer_result, indent=2))
    except Exception as error:
        marketer_result = {"status": "error", "reason": str(error)}
        print(f"\nAJO marketer workflow error: {error}")
    finally:
        try:
            client.close()
        except Exception as error:
            marketer_result = {
                "status": "error",
                "reason": f"Failed to close marketer MCP client: {error}",
            }

    return {"servers": server_results, "marketer": marketer_result}


def main():
    parser = argparse.ArgumentParser(description="Run MCP-backed agent orchestration.")
    parser.add_argument(
        "--complete-demo",
        action="store_true",
        help="Run all server demos followed by the multi-step AJO marketer workflow.",
    )
    parser.add_argument(
        "--all-servers",
        action="store_true",
        help="Run each enterprise task against all Adobe MCP servers.",
    )
    parser.add_argument("--server", choices=ADOBE_MCP_CLIENTS)
    parser.add_argument("--command", help="Override the MCP server launch command.")
    parser.add_argument("--tool", help="Tool name to invoke on the selected server.")
    parser.add_argument("--arguments", type=json.loads, default={})
    parser.add_argument(
        "--workflow",
        type=json.loads,
        help="Run an ordered Adobe workflow JSON object through the local wrapper.",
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
    if args.complete_demo and (
        args.all_servers
        or args.server is not None
        or args.tool is not None
        or args.workflow is not None
        or args.marketer_demo
    ):
        parser.error("--complete-demo cannot be combined with another execution mode.")
    if args.all_servers and (
        args.server is not None
        or args.tool is not None
        or args.workflow is not None
        or args.marketer_demo
    ):
        parser.error("--all-servers cannot be combined with per-server or workflow options.")
    if args.workflow is not None and args.marketer_demo:
        parser.error("--workflow and --marketer-demo cannot be combined.")
    if args.workflow is not None and (
        not isinstance(args.workflow, dict)
        or not isinstance(args.workflow.get("steps"), list)
    ):
        parser.error("--workflow must be a JSON object containing a steps list.")
    if args.server is not None and args.tool is None:
        parser.error("--tool is required when selecting an Adobe MCP server.")
    if args.command is not None and not (
        args.server is not None or args.all_servers or args.complete_demo
    ):
        parser.error("--command requires --server, --all-servers, or --complete-demo.")

    if args.complete_demo:
        run_complete_demo(args.command, args.channel)
        return

    if args.all_servers:
        enterprise_workflow(all_servers=True, command=args.command)
        return

    if args.workflow is not None or args.marketer_demo:
        client = create_client()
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

    client = create_client(args.server, args.command)
    try:
        client.initialize()
        if args.tool:
            agent = EnterpriseAgent(
                "Enterprise Agent",
                client,
                create_specialists(client),
            )
            agent.execute_task(args.tool, args.arguments)
        else:
            enterprise_workflow(client)
    finally:
        client.close()


if __name__ == "__main__":
    main()