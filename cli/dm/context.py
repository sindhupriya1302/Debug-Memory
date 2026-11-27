import platform
import subprocess
import sys
import shutil
from typing import Dict, Any

class ExecutionContextCapture:
    """
    Captures rich execution context from the developer's system:
    - OS Name and Architecture
    - Language / Compiler / Container Runtimes (Python, Node, GCC/Clang, Docker)
    - Recent Git diff, modified files, branch, and status
    """
    @staticmethod
    def detect_runtime() -> Dict[str, str]:
        os_info = f"{platform.system()} {platform.release()}"
        
        # Determine primary runtime
        # Check python
        py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        
        # Check node
        node_ver = "unknown"
        if shutil.which("node"):
            try:
                out = subprocess.check_output(["node", "--version"], stderr=subprocess.DEVNULL, text=True).strip()
                node_ver = out
            except Exception:
                pass

        # Check docker
        docker_ver = "unknown"
        if shutil.which("docker"):
            try:
                out = subprocess.check_output(["docker", "--version"], stderr=subprocess.DEVNULL, text=True).strip()
                docker_ver = out
            except Exception:
                pass

        return {
            "os_name": os_info,
            "runtime_name": "python",
            "runtime_version": py_ver,
            "node_version": node_ver,
            "docker_version": docker_ver
        }

    @staticmethod
    def capture_git_context() -> Dict[str, Any]:
        """Captures recent git diff and changed files if in a repository."""
        if not shutil.which("git"):
            return {"in_git_repo": False}

        try:
            # Check if repo
            subprocess.check_call(["git", "rev-parse", "--is-inside-work-tree"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            # Diff
            diff = subprocess.check_output(["git", "diff", "HEAD~1"], stderr=subprocess.DEVNULL, text=True)[:2000]
            if not diff:
                diff = subprocess.check_output(["git", "diff"], stderr=subprocess.DEVNULL, text=True)[:2000]
                
            # Status / modified files
            status_out = subprocess.check_output(["git", "status", "--porcelain"], stderr=subprocess.DEVNULL, text=True)
            modified_files = [line.strip().split()[-1] for line in status_out.splitlines() if line.strip()][:10]
            
            # Active branch
            branch = subprocess.check_output(["git", "branch", "--show-current"], stderr=subprocess.DEVNULL, text=True).strip()

            return {
                "in_git_repo": True,
                "branch": branch,
                "modified_files": modified_files,
                "diff": diff
            }
        except Exception:
            return {"in_git_repo": False}
