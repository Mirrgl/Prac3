#!/usr/bin/env python3

import argparse
import sys
import os
import signal
from typing import Optional, List

import daemon
from daemon import pidfile as daemon_pidfile

from python_agent.siem_agent import SIEMAgent

EXIT_SUCCESS = 0
EXIT_CONFIG_ERROR = 1
EXIT_INIT_ERROR = 2
EXIT_DAEMON_ERROR = 3
EXIT_RUNTIME_ERROR = 4

def get_default_paths() -> tuple:
    if os.geteuid() == 0:
        return "/var/run/siem-agent.pid", "/var/log/siem-agent.log"
    else:
        return "/tmp/siem-agent.pid", "/tmp/siem-agent.log"

DEFAULT_PID_FILE, DEFAULT_LOG_FILE = get_default_paths()

def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python_agent", formatter_class=argparse.RawDescriptionHelpFormatter,)
    
    parser.add_argument("-c", "--config", required=True, metavar="FILE")
    
    parser.add_argument("-d", "--daemon", action="store_true")
    
    parser.add_argument("-l", "--logfile", metavar="FILE", default=DEFAULT_LOG_FILE)
    
    return parser.parse_args()

def validate_config_path(config_path: str) -> bool:
    if not os.path.exists(config_path):
        print(f"Error: Configuration file not found: {config_path}", file=sys.stderr)
        return False
    
    if not os.path.isfile(config_path):
        print(f"Error: Configuration path is not a file: {config_path}", file=sys.stderr)
        return False
    
    if not os.access(config_path, os.R_OK):
        print(f"Error: Configuration file is not readable: {config_path}", file=sys.stderr)
        return False
    
    return True

def create_daemon_context(agent: SIEMAgent, pidfile_path: str, logfile_path: str, files_preserve: Optional[List] = None) -> daemon.DaemonContext:
    log_file = open(logfile_path, 'a+')
    
    pid_lockfile = daemon_pidfile.TimeoutPIDLockFile(pidfile_path)
    
    context = daemon.DaemonContext(
        working_directory='/',
        umask=0o022,
        pidfile=pid_lockfile,
        stdout=log_file,
        stderr=log_file,
        files_preserve=files_preserve or [],
        signal_map={
            signal.SIGTERM: SIEMAgent._handle_sigterm,
            signal.SIGHUP: SIEMAgent._handle_sighup,
            signal.SIGPIPE: None,
        }
    )
    
    return context


def check_pid_lock(pidfile_path: str) -> bool:
    if os.path.exists(pidfile_path):
        try:
            with open(pidfile_path, 'r') as f:
                pid = int(f.read().strip())
            os.kill(pid, 0)
            return False
        except (ValueError, ProcessLookupError, PermissionError):
            pass
        except OSError:
            return False
    
    return True

def run_daemon(agent: SIEMAgent, args: argparse.Namespace) -> int:
    if not check_pid_lock(DEFAULT_PID_FILE):
        print(f"Error: Another instance is already running (PID file: {DEFAULT_PID_FILE})", 
              file=sys.stderr)
        return EXIT_DAEMON_ERROR
    
    files_preserve = agent.get_preserved_file_descriptors()
    
    context = create_daemon_context(
        pidfile_path=DEFAULT_PID_FILE,
        logfile_path=args.logfile,
        agent=agent,
        files_preserve=files_preserve
    )
    
    try:
        with context:
            agent.run()
    except Exception as e:
        error_msg = str(e)
        if "already locked" in error_msg.lower() or "PIDLockFile" in error_msg:
            print(f"Error: Cannot acquire PID file lock: {e}", file=sys.stderr)
            print(f"Another instance may be running. Check {DEFAULT_PID_FILE}", file=sys.stderr)
            return EXIT_DAEMON_ERROR
        else:
            print(f"Error: Daemon runtime error: {e}", file=sys.stderr)
            return EXIT_RUNTIME_ERROR
    finally:
        agent.stop()
    
    return EXIT_SUCCESS

def run_in_console(agent: SIEMAgent) -> int:
    agent.setup_signal_handlers()
    
    try:
        agent.run()
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as e:
        print(f"Error: Runtime error: {e}", file=sys.stderr)
        agent.stop()
        return EXIT_RUNTIME_ERROR
    finally:
        agent.stop()
    
    return EXIT_SUCCESS


def main() -> int:
    args = parse_arguments()
    
    if not validate_config_path(args.config):
        return EXIT_CONFIG_ERROR
    
    try:
        agent = SIEMAgent(args.config)
    except Exception as e:
        print(f"Error: Failed to create SIEMAgent: {e}", file=sys.stderr)
        return EXIT_INIT_ERROR
    
    if not agent.initialize():
        print("Error: Failed to initialize agent", file=sys.stderr)
        return EXIT_INIT_ERROR
    
    if args.daemon:
        print(f"Starting SIEM Agent as daemon (PID file: {DEFAULT_PID_FILE})...")
        return run_daemon(agent, args)
    else:
        return run_in_console(agent)

if __name__ == "__main__":
    sys.exit(main())
