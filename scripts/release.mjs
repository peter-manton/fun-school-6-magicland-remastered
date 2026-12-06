import { execFileSync } from "node:child_process";
import semanticRelease, { getLogger, resolveConfig, resolveEnvCi } from "@semantic-release/core";

const args = process.argv.slice(2);
if (args.length > 1 || (args.length === 1 && args[0] !== "--dry-run")) {
  throw new Error("The only supported release option is --dry-run.");
}
const dryRun = args[0] === "--dry-run";
const { env, stdout, stderr } = process;
if (!dryRun && (env.GITHUB_ACTIONS !== "true" || env.GITHUB_EVENT_NAME !== "push" || env.GITHUB_REF !== "refs/heads/main")) {
  throw new Error("Publication is only allowed for a GitHub Actions push to main.");
}

const cwd = process.cwd();
const envCi = resolveEnvCi({ cwd, env });
if (!dryRun) {
  const head = execFileSync("git", ["rev-parse", "HEAD"], { cwd, encoding: "utf8" }).trim();
  if (envCi.isPr || envCi.branch !== "main" || head !== env.GITHUB_SHA) {
    throw new Error("Publication must use the tested main commit.");
  }
}

const context = { cwd, env, envCi, stdout, stderr, logger: getLogger({ stdout, stderr }) };
const { options, plugins } = await resolveConfig(context, { dryRun }, { buildPlugins: true });
await semanticRelease({ context: { ...context, options }, plugins });
