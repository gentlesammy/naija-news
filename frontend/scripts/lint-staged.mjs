import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const frontend = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
const files = process.argv
  .slice(2)
  .map((file) => path.relative(frontend, path.resolve(file)));
if (files.some((file) => file.startsWith("..") || path.isAbsolute(file))) {
  throw new Error("ESLint received a path outside frontend/");
}
if (files.length > 0) {
  const eslint = path.join(
    frontend,
    "node_modules",
    "eslint",
    "bin",
    "eslint.js",
  );
  const result = spawnSync(process.execPath, [eslint, ...files], {
    cwd: frontend,
    stdio: "inherit",
  });
  if (result.error) throw result.error;
  process.exit(result.status ?? 1);
}
