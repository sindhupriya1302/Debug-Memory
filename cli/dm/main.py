import typer
import subprocess
import sys
import httpx
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from cli.dm.context import ExecutionContextCapture

app = typer.Typer(
    name="dm",
    help="DebugMemory: Context-Aware Terminal & Stack-Trace Incident Resolution Agent CLI"
)

console = Console()
DEFAULT_API_URL = "http://localhost:8000/api/v1"

@app.command()
def run(
    command: list[str] = typer.Argument(..., help="The shell command to execute and monitor"),
    api_url: str = typer.Option(DEFAULT_API_URL, "--api-url", "-u", help="DebugMemory API URL")
):
    """
    Wraps execution of a terminal command.
    On non-zero exit code:
    1. Intercepts stdout/stderr and captured exit code.
    2. Automatically gathers OS, runtime metadata, and recent git diff.
    3. Sends context to DebugMemory FastAPI service.
    4. Renders a rich formatted patch resolution panel in your terminal.
    """
    cmd_str = " ".join(command)
    console.print(f"[bold cyan][DebugMemory][/bold cyan] Executing: [italic]{cmd_str}[/italic]")

    # Run the user's command
    process = subprocess.Popen(
        cmd_str,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    stdout, stderr = process.communicate()
    exit_code = process.returncode

    # Print normal output
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(stderr)

    if exit_code == 0:
        return

    # Non-zero exit code detected! Trigger resolution workflow
    console.print(f"\n[bold red]✖ Command failed with exit code {exit_code}[/bold red]")
    console.print("[dim]DebugMemory: Capturing runtime context and querying incident memory...[/dim]\n")

    # Capture execution context
    env_info = ExecutionContextCapture.detect_runtime()
    git_ctx = ExecutionContextCapture.capture_git_context()

    payload = {
        "command": cmd_str,
        "exit_code": exit_code,
        "raw_stack_trace": stderr if stderr.strip() else stdout,
        "environment": {
            "os_name": env_info["os_name"],
            "runtime_name": env_info["runtime_name"],
            "runtime_version": env_info["runtime_version"]
        },
        "git_context": git_ctx
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(f"{api_url}/diagnose", json=payload)
            if resp.status_code != 200:
                console.print(f"[red]Error from DebugMemory API ({resp.status_code}): {resp.text}[/red]")
                return
            data = resp.json()
    except Exception as e:
        console.print(f"[red]Could not reach DebugMemory API at {api_url}: {e}[/red]")
        return

    # Render Resolution
    incident_id = data["incident_id"]
    fix = data["fix"]
    source = data["source"]
    latency = data["latency_ms"]

    source_badge = {
        "verified_cache": "[bold green]⚡ VERIFIED CACHE HIT[/bold green]",
        "database_hybrid": "[bold blue]🔍 VERIFIED INCIDENT MATCH[/bold blue]",
        "llm": "[bold magenta]🤖 LLM + RETRIEVED CONTEXT[/bold magenta]",
        "agent_fallback": "[bold yellow]⚙ LOCAL FALLBACK[/bold yellow]",
    }.get(source, "[bold magenta]🤖 DIAGNOSIS[/bold magenta]")

    console.print(Panel(
        f"{source_badge}  |  Latency: [bold yellow]{latency}ms[/bold yellow]  |  Incident: [dim]{incident_id}[/dim]\n\n"
        f"[bold white]Root Cause:[/bold white] {fix['root_cause']}\n"
        f"[bold white]Confidence Score:[/bold white] {int(fix['confidence_score'] * 100)}%",
        title="[bold red]Incident Resolution[/bold red]",
        border_style="cyan"
    ))

    if fix.get("shell_commands"):
        console.print("\n[bold green]Suggested Shell Commands:[/bold green]")
        for sh_cmd in fix["shell_commands"]:
            console.print(f"  [cyan]$[/cyan] [bold]{sh_cmd}[/bold]")

    if fix.get("code_changes"):
        console.print("\n[bold yellow]Targeted Code / Config Changes:[/bold yellow]")
        for change in fix["code_changes"]:
            console.print(f"  [dim]{change}[/dim]")

    if fix.get("verification_step"):
        console.print(f"\n[bold magenta]Verification Step:[/bold magenta] [italic]{fix['verification_step']}[/italic]\n")

    console.print(f"[dim]Tip: If this solved your problem, mark it verified: [bold]dm verify {incident_id}[/bold][/dim]")
    console.print(f"[dim]To ask follow-up questions: [bold]dm ask {incident_id} \"your question\"[/bold][/dim]\n")

@app.command()
def verify(
    incident_id: str = typer.Argument(..., help="The incident ID to verify and upvote"),
    api_url: str = typer.Option(DEFAULT_API_URL, "--api-url", "-u", help="DebugMemory API URL")
):
    """Marks a suggested fix as verified and increments its community upvote score."""
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(f"{api_url}/fixes/{incident_id}/upvote")
            if resp.status_code == 200:
                data = resp.json()
                console.print(Panel(
                    f"[bold green]✔ Fix Verified Successfully![/bold green]\n"
                    f"Current Upvotes: [bold yellow]{data['upvotes']}[/bold yellow]\n"
                    f"{data['message']}",
                    border_style="green"
                ))
            else:
                console.print(f"[red]Verification failed ({resp.status_code}): {resp.text}[/red]")
    except Exception as e:
        console.print(f"[red]Could not reach DebugMemory backend: {e}[/red]")

@app.command()
def ask(
    incident_id: str = typer.Argument(..., help="The incident ID to continue debugging"),
    follow_up: str = typer.Argument(..., help="Your question or feedback on the suggested fix"),
    api_url: str = typer.Option(DEFAULT_API_URL, "--api-url", "-u", help="DebugMemory API URL")
):
    """Continues a stateful multi-turn debugging session stored in DebugMemory."""
    console.print(f"[dim]Querying DebugMemory session for incident {incident_id}...[/dim]")
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                f"{api_url}/sessions/{incident_id}/ask",
                json={"message": follow_up}
            )
            if resp.status_code == 200:
                data = resp.json()
                console.print(Panel(
                    f"[bold cyan]Assistant Reply:[/bold cyan]\n\n{data['reply']}",
                    title="[bold magenta]Multi-Turn Debugging Turn[/bold magenta]",
                    border_style="magenta"
                ))
            else:
                console.print(f"[red]Query failed ({resp.status_code}): {resp.text}[/red]")
    except Exception as e:
        console.print(f"[red]Could not reach DebugMemory backend: {e}[/red]")

if __name__ == "__main__":
    app()
