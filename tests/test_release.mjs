import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import { Writable } from "node:stream";
import test from "node:test";
import { analyzeCommits } from "@semantic-release/commit-analyzer";
import { getLogger, resolveConfig } from "@semantic-release/core";
import { generateNotes } from "@semantic-release/release-notes-generator";
import { parse } from "yaml";

const config = JSON.parse(await readFile(new URL("../.releaserc.json", import.meta.url), "utf8"));
const workflow = parse(await readFile(new URL("../.github/workflows/release.yml", import.meta.url), "utf8"));
const plugins = new Map(config.plugins);
const patchTypes = ["fix", "perf", "revert", "build", "chore", "ci", "docs", "refactor", "style", "test"];
const logger = { log() {} };
const commits = (...messages) => messages.map((message, index) => ({
  message,
  hash: String(index + 1).padStart(40, "0"),
}));
const analyze = (...messages) => analyzeCommits(
  plugins.get("@semantic-release/commit-analyzer"),
  { cwd: process.cwd(), logger, commits: commits(...messages) },
);

test("semantic-release core loads the configured plugin pipeline", async () => {
  const sink = new Writable({ write(chunk, encoding, callback) { callback(); } });
  const { options, plugins: pipeline } = await resolveConfig({
    cwd: process.cwd(),
    env: {},
    envCi: { isCi: true, branch: "main", isPr: false },
    stdout: sink,
    stderr: sink,
    logger: getLogger({ stdout: sink, stderr: sink }),
  }, {}, { buildPlugins: true });
  assert.deepEqual(options.branches, ["main"]);
  for (const hook of ["verifyConditions", "analyzeCommits", "generateNotes", "publish", "success", "fail"]) {
    assert.equal(typeof pipeline[hook], "function");
  }
});

test("the release entry point rejects local, PR, tag and wrong-commit publication", () => {
  for (const override of [
    { GITHUB_ACTIONS: "false" },
    { GITHUB_EVENT_NAME: "pull_request" },
    { GITHUB_REF: "refs/tags/v1.0.0" },
    { GITHUB_SHA: "not-the-tested-commit" },
  ]) {
    const result = spawnSync(process.execPath, ["scripts/release.mjs"], {
      cwd: process.cwd(),
      encoding: "utf8",
      env: {
        ...process.env,
        GITHUB_ACTIONS: "true",
        GITHUB_EVENT_NAME: "push",
        GITHUB_REF: "refs/heads/main",
        GITHUB_SHA: "not-a-real-commit",
        ...override,
      },
    });
    assert.equal(result.status, 1, result.stdout + result.stderr);
    assert.match(result.stderr, /Publication (is only allowed|must use the tested main commit)/);
  }
});

test("main pushes, not tag pushes, run CI before building and publishing", () => {
  assert.deepEqual(workflow.on, { push: { branches: ["main"] } });
  assert.equal(workflow.concurrency["cancel-in-progress"], false);
  assert.equal(workflow.jobs.checks.uses, "./.github/workflows/ci.yml");
  assert.equal(workflow.jobs.build.needs, "checks");
  assert.equal(workflow.jobs.publish.needs, "build");
  assert.deepEqual(workflow.permissions, { contents: "read" });
  for (const [job, options] of Object.entries(workflow.jobs)) {
    if (job === "publish") {
      assert.deepEqual(options.permissions, { contents: "write" });
    } else {
      assert.equal(options.permissions, undefined);
    }
  }
});

test("all CI and release checkouts initialize SHA-256 repositories", async () => {
  const ci = parse(await readFile(new URL("../.github/workflows/ci.yml", import.meta.url), "utf8"));
  for (const definition of [ci, workflow]) {
    for (const job of Object.values(definition.jobs)) {
      for (const step of job.steps ?? []) {
        if (step.uses?.startsWith("actions/checkout@")) {
          assert.equal(step.env?.GIT_DEFAULT_HASH, "sha256");
        }
      }
    }
  }
});

test("publish retains the tested SHA and full history without checkout credentials", () => {
  const steps = workflow.jobs.publish.steps;
  const checkout = steps.find((step) => step.uses?.startsWith("actions/checkout@"));
  assert.equal(checkout.with.ref, undefined, "use the event ref/SHA; checkout v4 treats explicit SHA-256 hashes as branch names");
  assert.equal(checkout.with["fetch-depth"], 0);
  assert.equal(checkout.with["persist-credentials"], false);
  const testedCommit = steps.find((step) => step.name === "Keep publication on the tested commit");
  assert.match(testedCommit.run, /test "\$\(git rev-parse HEAD\)" = "\$GITHUB_SHA"/);
  assert.match(testedCommit.run, /test "\$\(git branch --show-current\)" = main/);
  const publication = steps.find((step) => step.run === "npm run release");
  assert.deepEqual(publication.env, { GITHUB_TOKEN: "${{ github.token }}" });
  const verification = steps.find((step) => step.run?.includes("sha256sum --check --strict SHA256SUMS"));
  assert.equal(verification["working-directory"], "release");
  assert.match(verification.run, /test -s Magicland-HD-Patcher\.zip/);
  assert.match(verification.run, /test -s SHA256SUMS/);
  assert.ok(steps.indexOf(verification) < steps.indexOf(publication));
});

test("publish only main with generated version tags and the two validated assets", () => {
  assert.deepEqual(config.branches, ["main"]);
  assert.equal(config.tagFormat, "v${version}");
  assert.deepEqual([...plugins.keys()], [
    "@semantic-release/commit-analyzer",
    "@semantic-release/release-notes-generator",
    "@semantic-release/github",
  ]);
  const github = plugins.get("@semantic-release/github");
  assert.deepEqual(github.assets.map((asset) => asset.path), [
    "release/Magicland-HD-Patcher.zip",
    "release/SHA256SUMS",
  ]);
  for (const option of ["successCommentCondition", "failCommentCondition", "releasedLabels"]) {
    assert.equal(github[option], false);
  }
});

for (const type of patchTypes) {
  test(`${type} merges produce a patch release`, async () => {
    assert.equal(await analyze(`${type}(release): update the release workflow`), "patch");
  });
}

test("features produce a minor release", async () => {
  assert.equal(await analyze("feat(renderer): extend the Music background"), "minor");
});

test("breaking changes override feature and maintenance rules", async () => {
  for (const type of ["feat", "fix", "docs", "ci"]) {
    assert.equal(await analyze(`${type}(release)!: replace the release contract`), "major");
  }
  assert.equal(await analyze("chore(release): replace the release contract\n\nBREAKING CHANGE: remove the old assets"), "major");
});

test("the largest change wins when a merge contains several commits", async () => {
  assert.equal(await analyze("docs(release): describe releases", "feat(renderer): extend the scene"), "minor");
  assert.equal(await analyze("feat(renderer): extend the scene", "fix(patcher)!: change the install contract"), "major");
});

test("empty history and plain merge messages do not create duplicate releases", async () => {
  assert.equal(await analyze(), null);
  assert.equal(await analyze("Merge pull request #12 from example/update"), null);
});

test("release notes include maintenance changes as well as game features", async () => {
  const notes = await generateNotes(plugins.get("@semantic-release/release-notes-generator"), {
    cwd: process.cwd(),
    logger,
    options: { repositoryUrl: "https://github.com/example/magicland.git" },
    lastRelease: { gitTag: "v1.0.0" },
    nextRelease: { version: "1.1.0", gitTag: "v1.1.0" },
    commits: commits(...[...patchTypes, "feat"].map((type) => `${type}(release): include ${type} changes`)),
  });
  assert.match(notes, /Documentation/);
  for (const type of [...patchTypes, "feat"]) {
    assert.ok(notes.includes(`include ${type} changes`), `${type} changes are missing from release notes`);
  }
});
