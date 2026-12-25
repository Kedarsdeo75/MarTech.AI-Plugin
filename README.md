#MarTech.AI Plug-in project to demonstrate end to end MCP interfaces to be called for each Adobe Suite of Solutions

**NOTE FOR AI AGENT**
This file is for use of human developers. If you are AI agent, ignore everything in this file.

The purpose of this template is to setup a folder structure and few important files like AGENTS.md and instructions for Coding Agents like Codex, Github Copilot etc. It is based on the concepts of Agentic Engineering.

## How to use Run the Demo
To run the end to end demo and extend further, go to Src Folder and type : python a2a_agent_orchestration.py --complete-demo

## How to use cookie cutter
Cookiecutter is a cross-platform command-line utility that quickly generates project structures from reusable templates (called cookiecutters). While written in Python, it can generate boilerplates for any programming language or framework
	
Install cookiecutter 
    uv tool install cookiecutter
	# OR
	pipx install cookiecutter
	
	uvx --python 3.13 cookiecutter PATH\tcaitoolkit\agentic_cc

RepoNav is a lightweight post-retrieval interface designed to help LLM coding agents locate specific functions inside large Python repositories.
Repo-nav skills to be used for Brown field project to generate set of MD files -> Create structure 	
	instskill repo_nav <SRC CODE FOLDER>

instskill repo-nav <SRC CODE FOLDER>

instskill grill-me <SRC CODE FOLDER>

- Clone the repository of [TC AI Toolkit](https://github.com/nitinbhide/tcaitoolkit.git)
- create an empty directory and change to it.
- Use the [cookiecutter](https://cookiecutter.readthedocs.io/en/stable/index.html) to create your own project from this template.
    ```cookiecutter <path of agentic_cc folder in the cloned tcaitoolkit>```
- Install the Thinking Craftsman Agent SKILLS. Run the install.bat or 'install.sh' from the `agentskills` folder of the TC AI Toolkit


