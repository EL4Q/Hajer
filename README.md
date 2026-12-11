# (Note from EL4Q: my lazy ahh couldn't write a README so I kinda used AI to write it this time. (sorry))

![Serial Experiments Lain GIF](https://media.tenor.com/XLprFoJLe6kAAAAi/lain-serial-experiments-lain.gif)

Hajer is a desktop AI assistant that lets you interact with AI directly from your desktop. You can ask questions, get programming assistance, manage files, execute terminal commands, and perform everyday tasks using natural language.

### Get Hajer ofcccc:

```bash
git clone https://github.com/EL4Q/Hajer
```

# (Just in case you forget):

```bash
cd Hajer
```

### Then install dependencies

Run the following command:

```bash
pip install -r requirements.txt
```

### Usage:

1. Launch Hajer

Start the application from its project directory:

```bash
python hajer.py
```
On the first launch, Hajer will ask for your name. Enter it to complete the initial setup.

If you haven't configured an AI provider yet, Hajer will prompt you to use /setapikey.

2. Interacting with Hajer

Type directly into the input field and press Enter to send a message.

You can communicate with Hajer using natural language without memorizing complicated commands.

General conversation

```text
hi
what's your name?
what can you help me with?
explain what Python is
```

Working with files

```text
read main.py and explain what it does
create a file called notes.txt
with the content "Hello World"

find all Python files in the current directory

replace the old function in app.py
with a more efficient implementation
```

Programming assistance

```text
explain this function

find potential bugs in main.py

help me debug this error

refactor this code to make it cleaner

add comments to explain the important parts
```

Hajer uses AI-powered tools to interpret requests and interact with your local files when necessary.

3. Execute Terminal Commands

You can execute shell commands directly through Hajer's input field using the /c prefix.

Syntax:

```bash
/c "command"
```

Examples:

```bash
/c "ls -la"
/c "pwd"
/c "git status"
/c "python --version"
/c "pip list"
```

You can also launch desktop applications:

```bash
/c "firefox"
/c "code"
/c "gedit"
```

Supported applications include common browsers, code editors, file managers, terminals, media players, and other desktop applications.

Commands that launch recognized GUI applications are started separately, allowing you to continue using Hajer while the application opens.

Important: Terminal commands execute on your system. Review commands before running them, especially those that modify files, install software, or require administrator privileges.

4. AI Provider Configuration

Hajer supports multiple AI providers, allowing you to choose the service and model you want to use.

Supported providers:

Provider	Default Model
OpenAI	gpt-4o-mini
Anthropic	claude-3-5-sonnet-latest
Groq	llama-3.3-70b-versatile
OpenRouter	openai/gpt-4o-mini

To configure your provider:

Type /setapikey into the input field.
Select your preferred provider.
Enter your API key.
Optionally specify a custom model.
Click Save.

If you leave the model field empty, Hajer uses the provider's default model.

API credentials are stored locally in an encrypted configuration file rather than being saved as plain text.

5. Built-in Commands

Hajer includes built-in commands for managing its configuration and interacting with the terminal.

Command	Description
/setapikey	Opens the API configuration dialog.
/clearkey	Removes the stored API key and clears conversation history.
/c "command"	Executes a shell command.
6. File Operations

With an AI provider configured, Hajer can interact with files through its built-in tools.

Available operations include:

Operation	Description
Read files	Read and inspect text files.
Write files	Create new files or overwrite existing ones.
Edit files	Replace specific text within an existing file.
List directories	Display files and folders in a directory.

Example requests:

```text
read requirements.txt

create a file called todo.txt

add a new function to main.py

replace "Hello" with "Welcome" in index.html

show me the contents of the current directory
```

Relative file paths are resolved from the directory where Hajer was launched.

7. Package Installation

Hajer can install Python packages and system packages through its AI tools.

For example:

```text
install the requests package

install flask using pip

install git using the system package manager
```

For Python packages, Hajer supports regular installation and user-level installation.

When administrator privileges are required, Hajer prompts you for your sudo password through its input field.

8. Conversation History

Hajer automatically saves conversation messages locally so you can review previous interactions.

Click the H button next to the input field to open the history window.

From there, you can:

View previous messages.
Distinguish between your messages and Hajer's responses.
Clear the conversation history.

Conversation history is stored in hajer_history.json.

9. Tips for Better Results
Be descriptive: Give Hajer enough context to understand what you want.
Mention filenames: Specify which file you want Hajer to inspect or modify.
Use natural language: You don't need to memorize complicated instructions.
Use /c for direct commands: Useful when you already know the terminal command you want to execute.
Configure an AI provider: Without an API key, Hajer only supports a small set of predefined conversational responses.
Review important changes: Always check modifications to files and commands executed on your system.

Hajer brings AI assistance, programming support, file management, and terminal interaction together in one lightweight desktop application.
