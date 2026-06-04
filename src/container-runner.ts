/**
 * Container Runner for MatClaw
 * Spawns agent execution in containers and handles IPC
 */
import { ChildProcess, exec, spawn } from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';

import {
  AGENT_ENGINE,
  AGENT_MODEL,
  CONTAINER_GPU,
  CONTAINER_IMAGE,
  CONTAINER_MAX_OUTPUT_SIZE,
  CONTAINER_TIMEOUT,
  DATA_DIR,
  GROUPS_DIR,
  IDLE_TIMEOUT,
  TIMEZONE,
} from './config.js';
import { readEnvFile } from './env.js';
import { SHARED_SECRET_KEYS } from './secret-manifest.js';
import { resolveGroupFolderPath, resolveGroupIpcPath } from './group-folder.js';
import { logger } from './logger.js';
import {
  CONTAINER_RUNTIME_BIN,
  readonlyMountArgs,
  stopContainer,
} from './container-runtime.js';
import { validateAdditionalMounts } from './mount-security.js';
import { RegisteredGroup } from './types.js';
import { agentEvents } from './web/events.js';

// Sentinel markers for robust output parsing (must match agent-runner)
const OUTPUT_START_MARKER = '---MATCLAW_OUTPUT_START---';
const OUTPUT_END_MARKER = '---MATCLAW_OUTPUT_END---';

export interface ContainerInput {
  prompt: string;
  sessionId?: string;
  groupFolder: string;
  chatJid: string;
  isMain: boolean;
  isScheduledTask?: boolean;
  assistantName?: string;
  secrets?: Record<string, string>;
}

export interface ContainerOutput {
  status: 'success' | 'error';
  result: string | null;
  kind?: 'result' | 'session' | 'progress';
  progress?: string;
  progressType?: 'assistant' | 'tool' | 'heartbeat';
  newSessionId?: string;
  error?: string;
}

interface VolumeMount {
  hostPath: string;
  containerPath: string;
  readonly: boolean;
}

function buildVolumeMounts(
  group: RegisteredGroup,
  isMain: boolean,
): VolumeMount[] {
  const mounts: VolumeMount[] = [];
  const projectRoot = process.cwd();
  const homeDir = os.homedir();
  const groupDir = resolveGroupFolderPath(group.folder);

  if (isMain) {
    // Main gets the project root read-only. Writable paths the agent needs
    // (group folder, IPC, .claude/) are mounted separately below.
    // Read-only prevents the agent from modifying host application code
    // (src/, dist/, package.json, etc.) which would bypass the sandbox
    // entirely on next restart.
    mounts.push({
      hostPath: projectRoot,
      containerPath: '/workspace/project',
      readonly: true,
    });

    // Main also gets its group folder as the working directory
    mounts.push({
      hostPath: groupDir,
      containerPath: '/workspace/group',
      readonly: false,
    });
  } else {
    // Other groups only get their own folder
    mounts.push({
      hostPath: groupDir,
      containerPath: '/workspace/group',
      readonly: false,
    });

    // Global memory directory (read-only for non-main)
    // Only directory mounts are supported, not file mounts
    const globalDir = path.join(GROUPS_DIR, 'global');
    if (fs.existsSync(globalDir)) {
      mounts.push({
        hostPath: globalDir,
        containerPath: '/workspace/global',
        readonly: true,
      });
    }
  }

  // Per-group Claude sessions directory (isolated from other groups)
  // Each group gets their own .claude/ to prevent cross-group session access
  const groupSessionsDir = path.join(
    DATA_DIR,
    'sessions',
    group.folder,
    '.claude',
  );
  fs.mkdirSync(groupSessionsDir, { recursive: true });
  const settingsFile = path.join(groupSessionsDir, 'settings.json');
  if (!fs.existsSync(settingsFile)) {
    fs.writeFileSync(
      settingsFile,
      JSON.stringify(
        {
          env: {
            // Enable agent swarms (subagent orchestration)
            // https://code.claude.com/docs/en/agent-teams#orchestrate-teams-of-claude-code-sessions
            CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS: '1',
            // Load CLAUDE.md from additional mounted directories
            // https://code.claude.com/docs/en/memory#load-memory-from-additional-directories
            CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD: '1',
            // Enable Claude's memory feature (persists user preferences between sessions)
            // https://code.claude.com/docs/en/memory#manage-auto-memory
            CLAUDE_CODE_DISABLE_AUTO_MEMORY: '0',
          },
        },
        null,
        2,
      ) + '\n',
    );
  }

  // Sync skills from container/skills/ into each group's .claude/skills/
  // Preserves nested group structure: each top-level directory (with SKILL.md
  // index) is copied recursively. Agent discovers groups, then reads sub-skills.
  // Clean copy: remove destination first to avoid stale files from previous syncs.
  const skillsSrc = path.join(process.cwd(), 'container', 'skills');
  const skillsDst = path.join(groupSessionsDir, 'skills');
  if (fs.existsSync(skillsSrc)) {
    if (fs.existsSync(skillsDst)) {
      fs.rmSync(skillsDst, { recursive: true });
    }
    for (const entry of fs.readdirSync(skillsSrc)) {
      const srcDir = path.join(skillsSrc, entry);
      if (!fs.statSync(srcDir).isDirectory()) continue;
      const dstDir = path.join(skillsDst, entry);
      fs.cpSync(srcDir, dstDir, { recursive: true });
    }
  }
  mounts.push({
    hostPath: groupSessionsDir,
    containerPath: '/home/node/.claude',
    readonly: false,
  });

  const groupClaudeConfigFile = path.join(
    DATA_DIR,
    'sessions',
    group.folder,
    '.claude.json',
  );
  if (!fs.existsSync(groupClaudeConfigFile)) {
    const hostClaudeConfigFile = path.join(homeDir, '.claude.json');
    fs.mkdirSync(path.dirname(groupClaudeConfigFile), { recursive: true });
    if (fs.existsSync(hostClaudeConfigFile)) {
      fs.copyFileSync(hostClaudeConfigFile, groupClaudeConfigFile);
    } else {
      fs.writeFileSync(groupClaudeConfigFile, '{}\n');
    }
  }
  mounts.push({
    hostPath: groupClaudeConfigFile,
    containerPath: '/home/node/.claude.json',
    readonly: false,
  });

  // Gmail credentials directory (for Gmail MCP inside the container)
  const gmailDir = path.join(homeDir, '.gmail-mcp');
  if (fs.existsSync(gmailDir)) {
    mounts.push({
      hostPath: gmailDir,
      containerPath: '/home/node/.gmail-mcp',
      readonly: false, // MCP may need to refresh OAuth tokens
    });
  }

  // NotebookLM CLI/MCP credentials (from `nlm login` on host).
  // Mounted writable because the session cookies may be refreshed.
  for (const dirName of ['.notebooklm-mcp-cli', '.nlm']) {
    const notebookLmDir = path.join(homeDir, dirName);
    if (fs.existsSync(notebookLmDir)) {
      mounts.push({
        hostPath: notebookLmDir,
        containerPath: `/home/node/${dirName}`,
        readonly: false,
      });
    }
  }

  // Asta CLI credentials and local cache.
  const astaConfigDir = path.join(homeDir, '.config', 'asta-cli');
  if (fs.existsSync(astaConfigDir)) {
    mounts.push({
      hostPath: astaConfigDir,
      containerPath: '/home/node/.config/asta-cli',
      readonly: false,
    });
  }
  const astaHomeDir = path.join(homeDir, '.asta');
  if (fs.existsSync(astaHomeDir)) {
    mounts.push({
      hostPath: astaHomeDir,
      containerPath: '/home/node/.asta',
      readonly: false,
    });
  }

  // Codex OAuth credentials (from `codex login` on host)
  // Mounted read-only so the Codex CLI can authenticate without an API key.
  // The CodexEngine writes config.toml separately for MCP server config.
  const codexAuthFile = path.join(homeDir, '.codex', 'auth.json');
  if (fs.existsSync(codexAuthFile)) {
    // Ensure the target directory exists in the container's codex home
    const groupCodexDir = path.join(
      DATA_DIR,
      'sessions',
      group.folder,
      '.codex',
    );
    fs.mkdirSync(groupCodexDir, { recursive: true });
    // Copy auth.json so it coexists with engine-generated config.toml
    fs.copyFileSync(codexAuthFile, path.join(groupCodexDir, 'auth.json'));
    mounts.push({
      hostPath: groupCodexDir,
      containerPath: '/home/node/.codex',
      readonly: false, // CodexEngine writes config.toml here at runtime
    });
  }

  // VASP remote configuration (for vasp-remote script in container)
  const vaspConfigDir = path.join(homeDir, '.vasp-remote');
  if (fs.existsSync(vaspConfigDir)) {
    mounts.push({
      hostPath: vaspConfigDir,
      containerPath: '/home/node/.vasp-remote',
      readonly: true,
    });
  }

  // Dedicated SSH key for the HPC cluster (jobflow-remote / VASP).
  // This is a purpose-built keypair (~/.ssh-cluster/id_ed25519) authorized for
  // brian@10.0.0.5, kept separate from the host's personal ~/.ssh. When present
  // it OWNS the container's /home/node/.ssh so the agent uses the dedicated key.
  const clusterSshDir = path.join(homeDir, '.ssh-cluster');
  const hasClusterSsh = fs.existsSync(clusterSshDir);
  if (hasClusterSsh) {
    mounts.push({
      hostPath: clusterSshDir,
      containerPath: '/home/node/.ssh',
      readonly: true,
    });
  }

  // jobflow-remote project config (matclaw.yaml: workers, queue/jobstore).
  // Mounted read-only so the runner + jf/JobController inside the agent image
  // resolve the 'matclaw' project from ~/.jfremote.
  const jfRemoteDir = path.join(homeDir, '.config', 'matclaw-jfremote');
  if (fs.existsSync(jfRemoteDir)) {
    mounts.push({
      hostPath: jfRemoteDir,
      containerPath: '/home/node/.jfremote',
      readonly: true,
    });
  }

  // Patched matclaw_wrappers source, overlaid read-only on top of the image's
  // baked-in copy at /opt/matclaw-v2-python/matclaw_wrappers. The image's
  // wrappers may lag the source (an image rebuild ENOSPC'd); this mount lets us
  // ship the patched wrapper (e.g. jobflow_remote_mcp.fetch_results reading the
  // Mongo jobstore via JobController.get_job_output) without a rebuild.
  // matclaw_schemas is intentionally NOT overlaid — it stays from the image.
  const patchedWrappersDir = path.join(
    homeDir,
    'code',
    'beefcake-swarm',
    'python',
    'matclaw_wrappers',
  );
  if (fs.existsSync(patchedWrappersDir)) {
    mounts.push({
      hostPath: patchedWrappersDir,
      containerPath: '/opt/matclaw-v2-python/matclaw_wrappers',
      readonly: true,
    });
  }

  // Recompiled agent-runner files overlaid read-only on the image's baked-in
  // /app/dist. The image can lag source (a full ./container/build.sh ENOSPC's on
  // this host's tight disk), so when a host build is present we ship the changed
  // files via these mounts — the same no-rebuild strategy as matclaw_wrappers.
  // Only individual files are overlaid; siblings + node_modules stay from the
  // image (the source deltas add no deps). Rebuild with the image's own tsc:
  //   docker run --rm --user $(id -u):$(id -g) -e HOME=/tmp \
  //     -v <repo>/container/agent-runner/src:/app/src:ro \
  //     -v <repo>/container/agent-runner/dist:/app/dist \
  //     --entrypoint sh matclaw-agent:latest -lc 'cd /app && node_modules/.bin/tsc'
  // STOPGAP: a clean ./container/build.sh supersedes these — remove the host
  // container/agent-runner/dist tree afterward.
  const agentRunnerDist = path.join(
    homeDir,
    'code',
    'matclaw',
    'container',
    'agent-runner',
    'dist',
  );
  const agentRunnerOverlays: Array<[string, string]> = [
    // TOOL_USE_POLICY rule-6 EXECUTION LOCALITY + the findHeavyCompute Bash guard
    ['engines/claude.js', '/app/dist/engines/claude.js'],
    // schedule_task id alignment so cancel/pause/resume_task resolve the DB row
    ['ipc-mcp-stdio.js', '/app/dist/ipc-mcp-stdio.js'],
  ];
  for (const [rel, containerPath] of agentRunnerOverlays) {
    const hostFile = path.join(agentRunnerDist, rel);
    if (fs.existsSync(hostFile)) {
      mounts.push({ hostPath: hostFile, containerPath, readonly: true });
    }
  }

  // /etc/passwd + /etc/group shim for the runtime uid. The image only ships a
  // passwd entry for uid 1000 (node), but containers run as the host uid
  // (process.getuid(), e.g. 1002). Without a matching entry getpwuid() fails and
  // the OpenSSH CLI aborts ("No user exists for uid N") before it ever connects,
  // so any agent shell-out to ssh/scp dies (jobflow-remote via paramiko is
  // unaffected). When base files captured from the image are present
  // (~/.config/matclaw-agent/{passwd,group}.base), regenerate combined files =
  // image base + an entry for the actual runtime uid/gid and overlay them
  // read-only. No image rebuild; adapts automatically if the service uid changes.
  const runUid = process.getuid?.();
  const runGid = process.getgid?.();
  if (
    runUid !== undefined &&
    runGid !== undefined &&
    runUid !== 0 &&
    runUid !== 1000
  ) {
    const agentCfgDir = path.join(homeDir, '.config', 'matclaw-agent');
    const passwdBase = path.join(agentCfgDir, 'passwd.base');
    const groupBase = path.join(agentCfgDir, 'group.base');
    if (fs.existsSync(passwdBase) && fs.existsSync(groupBase)) {
      const passwdFile = path.join(agentCfgDir, 'passwd');
      const groupFile = path.join(agentCfgDir, 'group');
      const basePw =
        fs.readFileSync(passwdBase, 'utf8').replace(/\s*$/, '') + '\n';
      const baseGr =
        fs.readFileSync(groupBase, 'utf8').replace(/\s*$/, '') + '\n';
      fs.writeFileSync(
        passwdFile,
        basePw + `matclaw:x:${runUid}:${runGid}::/home/node:/bin/bash\n`,
      );
      fs.writeFileSync(groupFile, baseGr + `matclaw:x:${runGid}:\n`);
      mounts.push({
        hostPath: passwdFile,
        containerPath: '/etc/passwd',
        readonly: true,
      });
      mounts.push({
        hostPath: groupFile,
        containerPath: '/etc/group',
        readonly: true,
      });
    }
  }

  // SSH keys for VASP remote cluster access (legacy personal key). Skipped when
  // the dedicated cluster key above is present, since both target /home/node/.ssh
  // and the dedicated key takes precedence.
  const sshDir = path.join(homeDir, '.ssh');
  if (!hasClusterSsh && fs.existsSync(vaspConfigDir) && fs.existsSync(sshDir)) {
    mounts.push({
      hostPath: sshDir,
      containerPath: '/home/node/.ssh',
      readonly: true,
    });
  }

  // Per-group IPC namespace: each group gets its own IPC directory
  // This prevents cross-group privilege escalation via IPC
  const groupIpcDir = resolveGroupIpcPath(group.folder);
  fs.mkdirSync(path.join(groupIpcDir, 'messages'), { recursive: true });
  fs.mkdirSync(path.join(groupIpcDir, 'tasks'), { recursive: true });
  fs.mkdirSync(path.join(groupIpcDir, 'input'), { recursive: true });
  mounts.push({
    hostPath: groupIpcDir,
    containerPath: '/workspace/ipc',
    readonly: false,
  });

  // Copy agent-runner source into a per-group writable location so agents
  // can customize it (add tools, change behavior) without affecting other
  // groups. Recompiled on container startup via entrypoint.sh.
  const agentRunnerSrc = path.join(
    projectRoot,
    'container',
    'agent-runner',
    'src',
  );
  const groupAgentRunnerDir = path.join(
    DATA_DIR,
    'sessions',
    group.folder,
    'agent-runner-src',
  );
  if (fs.existsSync(agentRunnerSrc)) {
    if (fs.existsSync(groupAgentRunnerDir)) {
      fs.rmSync(groupAgentRunnerDir, { recursive: true });
    }
    fs.cpSync(agentRunnerSrc, groupAgentRunnerDir, { recursive: true });
  }
  mounts.push({
    hostPath: groupAgentRunnerDir,
    containerPath: '/app/src',
    readonly: false,
  });

  // Additional mounts validated against external allowlist (tamper-proof from containers)
  if (group.containerConfig?.additionalMounts) {
    const validatedMounts = validateAdditionalMounts(
      group.containerConfig.additionalMounts,
      group.name,
      isMain,
    );
    mounts.push(...validatedMounts);
  }

  return mounts;
}

/**
 * Read allowed secrets from .env for passing to the container via stdin.
 * Secrets are never written to disk or mounted as files.
 */
function readSecrets(): Record<string, string> {
  return readEnvFile([...SHARED_SECRET_KEYS]);
}

function buildContainerArgs(
  mounts: VolumeMount[],
  containerName: string,
): string[] {
  const args: string[] = ['run', '-i', '--rm', '--name', containerName];
  const containerPath = [
    '/home/node/.local/bin',
    '/opt/conda/bin',
    '/opt/lammps/bin',
    '/opt/qe/bin',
    '/usr/local/sbin',
    '/usr/local/bin',
    '/usr/sbin',
    '/usr/bin',
    '/sbin',
    '/bin',
  ].join(':');

  // Pass GPU access to container if configured
  if (CONTAINER_GPU) {
    args.push('--gpus', 'all');
  }

  // Pass host timezone so container's local time matches the user's
  args.push('-e', `TZ=${TIMEZONE}`);

  // Keep CLI auth/cache resolution stable across all launch modes. Tools such
  // as NotebookLM store auth under /home/node and may install shims in
  // /home/node/.local/bin; make both paths explicit instead of relying on the
  // image default or the launching host user's environment.
  args.push('-e', 'HOME=/home/node');
  // The agent runs as a host uid with no /etc/passwd entry in the image, so set
  // USER/LOGNAME — otherwise Python's getpass.getuser() (used by mlip/atomate2/
  // jobflow_remote deps) raises "No username set in the environment" and the tool dies.
  args.push('-e', 'USER=matclaw');
  args.push('-e', 'LOGNAME=matclaw');
  args.push('-e', `PATH=${containerPath}`);

  // Materials Project (mp) MCP runs as a nested `docker run`, so the agent
  // container needs the host docker socket (bead beefcake-b8ux0). SECURITY:
  // this grants the LLM-driven agent host-root-equivalent docker access; it is
  // acceptable here because the deployment is private (Tailnet) and the agent
  // already runs as root for MPI/compute. Operator-approved 2026-05-29.
  args.push('-v', '/var/run/docker.sock:/var/run/docker.sock');
  // The agent runs as the host uid (below), which is not in the socket's group
  // inside the container — so add the socket's gid as a supplementary group, or
  // the nested `docker run` for the mp MCP gets EACCES and the tool never starts.
  try {
    const sockGid = fs.statSync('/var/run/docker.sock').gid;
    args.push('--group-add', String(sockGid));
  } catch {
    /* socket missing (e.g. no docker) — mp MCP simply won't be available */
  }

  // Pass agent engine and model selection to container.
  // Read fresh from .env each time so users can switch without restarting.
  const freshConfig = readEnvFile(['AGENT_ENGINE', 'AGENT_MODEL']);
  const engine = freshConfig.AGENT_ENGINE || AGENT_ENGINE;
  const model = freshConfig.AGENT_MODEL || AGENT_MODEL;
  args.push('-e', `AGENT_ENGINE=${engine}`);
  if (model) {
    args.push('-e', `AGENT_MODEL=${model}`);
  }

  // Run as host user so bind-mounted files are accessible.
  // Skip when running as root (uid 0), as the container's node user (uid 1000),
  // or when getuid is unavailable (native Windows without WSL).
  const hostUid = process.getuid?.();
  const hostGid = process.getgid?.();
  if (hostUid != null && hostUid !== 0 && hostUid !== 1000) {
    args.push('--user', `${hostUid}:${hostGid}`);
  }

  for (const mount of mounts) {
    if (mount.readonly) {
      args.push(...readonlyMountArgs(mount.hostPath, mount.containerPath));
    } else {
      args.push('-v', `${mount.hostPath}:${mount.containerPath}`);
    }
  }

  args.push(CONTAINER_IMAGE);

  return args;
}

// Docker-transport MCP images the agent launches via nested `docker run`
// (see container/agent-runner/src/integrations.ts — keep in sync). They are
// pulled on demand INSIDE the agent container, but a cold ~1.5GB pull races the
// SDK's fixed 30s MCP handshake timeout, so the server never registers and its
// tools are silently absent for the container's whole life (observed for `mp`).
// Warm them on the host's shared docker daemon once per orchestrator lifetime so
// the nested run is a cache hit. Best-effort: never block/fault a spawn on it.
const DOCKER_MCP_IMAGES = [
  'benedict2002/materials-project-mcp@sha256:b77c75cd6acb34905c940fdd0a732f0cb62d8957d0f9f964d708dad6f5fd49fd',
];
let dockerMcpWarm: Promise<void> | null = null;
function warmDockerMcpImages(): Promise<void> {
  if (!dockerMcpWarm) {
    dockerMcpWarm = (async () => {
      for (const image of DOCKER_MCP_IMAGES) {
        await new Promise<void>((resolve) => {
          const check = spawn('docker', ['image', 'inspect', image], {
            stdio: 'ignore',
          });
          check.on('error', () => resolve());
          check.on('close', (code) => {
            if (code === 0) return resolve(); // already cached
            logger.info({ image }, 'Pre-pulling docker-backed MCP image');
            const pull = spawn('docker', ['pull', image], { stdio: 'ignore' });
            pull.on('error', () => resolve());
            pull.on('close', () => resolve());
          });
        });
      }
    })();
  }
  return dockerMcpWarm;
}

export async function runContainerAgent(
  group: RegisteredGroup,
  input: ContainerInput,
  onProcess: (proc: ChildProcess, containerName: string) => void,
  onOutput?: (output: ContainerOutput) => Promise<void>,
): Promise<ContainerOutput> {
  const startTime = Date.now();

  // Ensure docker-backed MCP images are warm before the agent races the 30s
  // MCP handshake on its first cold start (memoized; only the first spawn pays).
  await warmDockerMcpImages();

  const groupDir = resolveGroupFolderPath(group.folder);
  fs.mkdirSync(groupDir, { recursive: true });

  const mounts = buildVolumeMounts(group, input.isMain);
  const safeName = group.folder.replace(/[^a-zA-Z0-9-]/g, '-');
  const containerName = `matclaw-${safeName}-${Date.now()}`;
  const containerArgs = buildContainerArgs(mounts, containerName);

  logger.debug(
    {
      group: group.name,
      containerName,
      mounts: mounts.map(
        (m) =>
          `${m.hostPath} -> ${m.containerPath}${m.readonly ? ' (ro)' : ''}`,
      ),
      containerArgs: containerArgs.join(' '),
    },
    'Container mount configuration',
  );

  logger.info(
    {
      group: group.name,
      containerName,
      mountCount: mounts.length,
      isMain: input.isMain,
    },
    'Spawning container agent',
  );

  const logsDir = path.join(groupDir, 'logs');
  fs.mkdirSync(logsDir, { recursive: true });

  // Real-time streaming log: appended as stdout/stderr arrives
  // Use `tail -f` on this file to watch agent activity live
  const liveLogPath = path.join(logsDir, 'container-live.log');
  const liveStream = fs.createWriteStream(liveLogPath, { flags: 'w' });

  return new Promise((resolve) => {
    const container = spawn(CONTAINER_RUNTIME_BIN, containerArgs, {
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    onProcess(container, containerName);

    let stdout = '';
    let stderr = '';
    let stdoutTruncated = false;
    let stderrTruncated = false;

    // Write live log header
    liveStream.write(`=== MatClaw Agent Live Log ===\n`);
    liveStream.write(`Started: ${new Date().toISOString()}\n`);
    liveStream.write(`Group: ${group.name}\n`);
    liveStream.write(`Container: ${containerName}\n`);
    liveStream.write(`${'='.repeat(60)}\n\n`);

    // Emit dashboard event: agent started
    agentEvents.emit('agent', {
      type: 'agent:start',
      group: group.name,
      groupFolder: group.folder,
      timestamp: new Date().toISOString(),
      data: { containerName, prompt: input.prompt },
    });

    // Pass secrets via stdin (never written to disk or mounted as files)
    input.secrets = readSecrets();
    container.stdin.write(JSON.stringify(input));
    container.stdin.end();
    // Remove secrets from input so they don't appear in logs
    delete input.secrets;

    // Streaming output: parse OUTPUT_START/END marker pairs as they arrive
    let parseBuffer = '';
    let newSessionId: string | undefined;
    let outputChain = Promise.resolve();

    container.stdout.on('data', (data) => {
      const chunk = data.toString();

      // Write to live log in real-time
      liveStream.write(chunk);

      // Emit dashboard event: stdout chunk
      agentEvents.emit('agent', {
        type: 'agent:stdout',
        group: group.name,
        groupFolder: group.folder,
        timestamp: new Date().toISOString(),
        data: { chunk },
      });

      // Always accumulate for logging
      if (!stdoutTruncated) {
        const remaining = CONTAINER_MAX_OUTPUT_SIZE - stdout.length;
        if (chunk.length > remaining) {
          stdout += chunk.slice(0, remaining);
          stdoutTruncated = true;
          logger.warn(
            { group: group.name, size: stdout.length },
            'Container stdout truncated due to size limit',
          );
        } else {
          stdout += chunk;
        }
      }

      // Stream-parse for output markers
      if (onOutput) {
        parseBuffer += chunk;
        let startIdx: number;
        while ((startIdx = parseBuffer.indexOf(OUTPUT_START_MARKER)) !== -1) {
          const endIdx = parseBuffer.indexOf(OUTPUT_END_MARKER, startIdx);
          if (endIdx === -1) break; // Incomplete pair, wait for more data

          const jsonStr = parseBuffer
            .slice(startIdx + OUTPUT_START_MARKER.length, endIdx)
            .trim();
          parseBuffer = parseBuffer.slice(endIdx + OUTPUT_END_MARKER.length);

          try {
            const parsed: ContainerOutput = JSON.parse(jsonStr);
            if (parsed.newSessionId) {
              newSessionId = parsed.newSessionId;
            }
            if (parsed.result) {
              hadFinalStreamingOutput = true;
            }
            // Activity detected — reset the hard timeout
            resetTimeout();
            // Emit dashboard event: parsed agent output
            agentEvents.emit('agent', {
              type: 'agent:output',
              group: group.name,
              groupFolder: group.folder,
              timestamp: new Date().toISOString(),
              data: { result: parsed.result, status: parsed.status },
            });
            // Call onOutput for all markers (including null results)
            // so idle timers start even for "silent" query completions.
            outputChain = outputChain.then(() => onOutput(parsed));
          } catch (err) {
            logger.warn(
              { group: group.name, error: err },
              'Failed to parse streamed output chunk',
            );
          }
        }
      }
    });

    container.stderr.on('data', (data) => {
      const chunk = data.toString();

      // Write stderr to live log with prefix
      const lines = chunk.trim().split('\n');
      for (const line of lines) {
        if (line) {
          liveStream.write(`[stderr] ${line}\n`);
          logger.debug({ container: group.folder }, line);
        }
      }

      // Emit dashboard event: stderr chunk
      agentEvents.emit('agent', {
        type: 'agent:stderr',
        group: group.name,
        groupFolder: group.folder,
        timestamp: new Date().toISOString(),
        data: { chunk },
      });
      // Don't reset timeout on stderr — SDK writes debug logs continuously.
      // Timeout only resets on actual output (OUTPUT_MARKER in stdout).
      if (stderrTruncated) return;
      const remaining = CONTAINER_MAX_OUTPUT_SIZE - stderr.length;
      if (chunk.length > remaining) {
        stderr += chunk.slice(0, remaining);
        stderrTruncated = true;
        logger.warn(
          { group: group.name, size: stderr.length },
          'Container stderr truncated due to size limit',
        );
      } else {
        stderr += chunk;
      }
    });

    let timedOut = false;
    let hadFinalStreamingOutput = false;
    const configTimeout = group.containerConfig?.timeout || CONTAINER_TIMEOUT;
    // Grace period: hard timeout must be at least IDLE_TIMEOUT + 30s so the
    // graceful _close sentinel has time to trigger before the hard kill fires.
    const timeoutMs = Math.max(configTimeout, IDLE_TIMEOUT + 30_000);

    const killOnTimeout = () => {
      timedOut = true;
      logger.error(
        { group: group.name, containerName },
        'Container timeout, stopping gracefully',
      );
      exec(stopContainer(containerName), { timeout: 15000 }, (err) => {
        if (err) {
          logger.warn(
            { group: group.name, containerName, err },
            'Graceful stop failed, force killing',
          );
          container.kill('SIGKILL');
        }
      });
    };

    let timeout = setTimeout(killOnTimeout, timeoutMs);

    // Reset the timeout whenever there's activity (streaming output)
    const resetTimeout = () => {
      clearTimeout(timeout);
      timeout = setTimeout(killOnTimeout, timeoutMs);
    };

    container.on('close', (code) => {
      clearTimeout(timeout);
      const duration = Date.now() - startTime;

      // Sync Codex OAuth token back to host after container exits.
      // The Codex CLI may have refreshed the token during a long-running session;
      // writing it back ensures the host's auth.json stays fresh for next run.
      if (AGENT_ENGINE === 'codex') {
        const hostAuthFile = path.join(os.homedir(), '.codex', 'auth.json');
        const groupAuthFile = path.join(
          DATA_DIR,
          'sessions',
          group.folder,
          '.codex',
          'auth.json',
        );
        try {
          if (fs.existsSync(groupAuthFile)) {
            const hostStat = fs.existsSync(hostAuthFile)
              ? fs.statSync(hostAuthFile).mtimeMs
              : 0;
            const groupStat = fs.statSync(groupAuthFile).mtimeMs;
            if (groupStat > hostStat) {
              fs.mkdirSync(path.dirname(hostAuthFile), { recursive: true });
              fs.copyFileSync(groupAuthFile, hostAuthFile);
              logger.info('Synced refreshed Codex OAuth token back to host');
            }
          }
        } catch (err) {
          logger.warn({ err }, 'Failed to sync Codex auth.json back to host');
        }
      }

      // Close the live log stream
      liveStream.write(`\n${'='.repeat(60)}\n`);
      liveStream.write(`Finished: ${new Date().toISOString()}\n`);
      liveStream.write(
        `Duration: ${Math.round(duration / 1000)}s | Exit Code: ${code}\n`,
      );
      liveStream.end();

      // Emit dashboard event: agent finished
      agentEvents.emit('agent', {
        type: 'agent:end',
        group: group.name,
        groupFolder: group.folder,
        timestamp: new Date().toISOString(),
        data: { duration, exitCode: code },
      });

      if (timedOut) {
        const ts = new Date().toISOString().replace(/[:.]/g, '-');
        const timeoutLog = path.join(logsDir, `container-${ts}.log`);
        fs.writeFileSync(
          timeoutLog,
          [
            `=== Container Run Log (TIMEOUT) ===`,
            `Timestamp: ${new Date().toISOString()}`,
            `Group: ${group.name}`,
            `Container: ${containerName}`,
            `Duration: ${duration}ms`,
            `Exit Code: ${code}`,
            `Had Final Streaming Output: ${hadFinalStreamingOutput}`,
          ].join('\n'),
        );

        // Timeout after output = idle cleanup, not failure.
        // The agent already sent its response; this is just the
        // container being reaped after the idle period expired.
        if (hadFinalStreamingOutput) {
          logger.info(
            { group: group.name, containerName, duration, code },
            'Container timed out after output (idle cleanup)',
          );
          outputChain.then(() => {
            resolve({
              status: 'success',
              result: null,
              newSessionId,
            });
          });
          return;
        }

        logger.error(
          { group: group.name, containerName, duration, code },
          'Container timed out with no output',
        );

        resolve({
          status: 'error',
          result: null,
          error: `Container timed out after ${configTimeout}ms`,
        });
        return;
      }

      const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
      const logFile = path.join(logsDir, `container-${timestamp}.log`);
      const isVerbose =
        process.env.LOG_LEVEL === 'debug' || process.env.LOG_LEVEL === 'trace';

      const logLines = [
        `=== Container Run Log ===`,
        `Timestamp: ${new Date().toISOString()}`,
        `Group: ${group.name}`,
        `IsMain: ${input.isMain}`,
        `Duration: ${duration}ms`,
        `Exit Code: ${code}`,
        `Stdout Truncated: ${stdoutTruncated}`,
        `Stderr Truncated: ${stderrTruncated}`,
        ``,
      ];

      const isError = code !== 0;

      if (isVerbose || isError) {
        logLines.push(
          `=== Input ===`,
          JSON.stringify(input, null, 2),
          ``,
          `=== Container Args ===`,
          containerArgs.join(' '),
          ``,
          `=== Mounts ===`,
          mounts
            .map(
              (m) =>
                `${m.hostPath} -> ${m.containerPath}${m.readonly ? ' (ro)' : ''}`,
            )
            .join('\n'),
          ``,
          `=== Stderr${stderrTruncated ? ' (TRUNCATED)' : ''} ===`,
          stderr,
          ``,
          `=== Stdout${stdoutTruncated ? ' (TRUNCATED)' : ''} ===`,
          stdout,
        );
      } else {
        logLines.push(
          `=== Input Summary ===`,
          `Prompt length: ${input.prompt.length} chars`,
          `Session ID: ${input.sessionId || 'new'}`,
          ``,
          `=== Mounts ===`,
          mounts
            .map((m) => `${m.containerPath}${m.readonly ? ' (ro)' : ''}`)
            .join('\n'),
          ``,
        );
      }

      fs.writeFileSync(logFile, logLines.join('\n'));
      logger.debug({ logFile, verbose: isVerbose }, 'Container log written');

      if (code !== 0) {
        // 137 = SIGKILL (docker kill), 143 = SIGTERM — expected when /stop or /new is used
        // 137 = SIGKILL (docker kill), 143 = SIGTERM — expected when /stop or /new is used
        const isSignalKill = code === 137 || code === 143;
        if (isSignalKill && hadFinalStreamingOutput) {
          logger.info(
            { group: group.name, code, duration },
            'Container killed after final output was already captured — not an error',
          );
          // Fall through to success handling below
        } else {
          logger.error(
            {
              group: group.name,
              code,
              duration,
              stderr,
              stdout,
              logFile,
            },
            'Container exited with error',
          );

          resolve({
            status: 'error',
            result: null,
            error: `Container exited with code ${code}: ${stderr.slice(-200)}`,
          });
          return;
        }
      }

      // Streaming mode: wait for output chain to settle, return completion marker
      if (onOutput) {
        outputChain.then(() => {
          logger.info(
            { group: group.name, duration, newSessionId },
            'Container completed (streaming mode)',
          );
          resolve({
            status: 'success',
            result: null,
            newSessionId,
          });
        });
        return;
      }

      // Legacy mode: parse the last output marker pair from accumulated stdout
      try {
        // Extract JSON between sentinel markers for robust parsing
        const startIdx = stdout.indexOf(OUTPUT_START_MARKER);
        const endIdx = stdout.indexOf(OUTPUT_END_MARKER);

        let jsonLine: string;
        if (startIdx !== -1 && endIdx !== -1 && endIdx > startIdx) {
          jsonLine = stdout
            .slice(startIdx + OUTPUT_START_MARKER.length, endIdx)
            .trim();
        } else {
          // Fallback: last non-empty line (backwards compatibility)
          const lines = stdout.trim().split('\n');
          jsonLine = lines[lines.length - 1];
        }

        const output: ContainerOutput = JSON.parse(jsonLine);

        logger.info(
          {
            group: group.name,
            duration,
            status: output.status,
            hasResult: !!output.result,
          },
          'Container completed',
        );

        resolve(output);
      } catch (err) {
        logger.error(
          {
            group: group.name,
            stdout,
            stderr,
            error: err,
          },
          'Failed to parse container output',
        );

        resolve({
          status: 'error',
          result: null,
          error: `Failed to parse container output: ${err instanceof Error ? err.message : String(err)}`,
        });
      }
    });

    container.on('error', (err) => {
      clearTimeout(timeout);
      logger.error(
        { group: group.name, containerName, error: err },
        'Container spawn error',
      );
      resolve({
        status: 'error',
        result: null,
        error: `Container spawn error: ${err.message}`,
      });
    });
  });
}

export function writeTasksSnapshot(
  groupFolder: string,
  isMain: boolean,
  tasks: Array<{
    id: string;
    groupFolder: string;
    prompt: string;
    schedule_type: string;
    schedule_value: string;
    status: string;
    next_run: string | null;
  }>,
): void {
  // Write filtered tasks to the group's IPC directory
  const groupIpcDir = resolveGroupIpcPath(groupFolder);
  fs.mkdirSync(groupIpcDir, { recursive: true });

  // Main sees all tasks, others only see their own
  const filteredTasks = isMain
    ? tasks
    : tasks.filter((t) => t.groupFolder === groupFolder);

  const tasksFile = path.join(groupIpcDir, 'current_tasks.json');
  fs.writeFileSync(tasksFile, JSON.stringify(filteredTasks, null, 2));
}

export interface AvailableGroup {
  jid: string;
  name: string;
  lastActivity: string;
  isRegistered: boolean;
}

/**
 * Write available groups snapshot for the container to read.
 * Only main group can see all available groups (for activation).
 * Non-main groups only see their own registration status.
 */
export function writeGroupsSnapshot(
  groupFolder: string,
  isMain: boolean,
  groups: AvailableGroup[],
  registeredJids: Set<string>,
): void {
  const groupIpcDir = resolveGroupIpcPath(groupFolder);
  fs.mkdirSync(groupIpcDir, { recursive: true });

  // Main sees all groups; others see nothing (they can't activate groups)
  const visibleGroups = isMain ? groups : [];

  const groupsFile = path.join(groupIpcDir, 'available_groups.json');
  fs.writeFileSync(
    groupsFile,
    JSON.stringify(
      {
        groups: visibleGroups,
        lastSync: new Date().toISOString(),
      },
      null,
      2,
    ),
  );
}
