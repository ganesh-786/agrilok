import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Runs vitest from a working directory whose drive letter is upper case.
//
// Windows keeps the drive letter in whatever case the launching program used,
// and VS Code opens terminals in "c:\...". Since vite 8.4 a lower-case drive
// makes vitest load its own runner twice, once per spelling, and every suite
// then fails at `describe` with "Cannot read properties of undefined (reading
// 'config')" before a single test runs. Changing directory inside the config
// is too late; it has to happen before vitest starts. Elsewhere this is a
// plain `vitest run`.

const here = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const cwd = here.replace(/^[a-z]:/, (drive) => drive.toUpperCase());
const child = spawn(
  process.execPath,
  [path.join(cwd, "node_modules/vitest/vitest.mjs"), "run", ...process.argv.slice(2)],
  { cwd, stdio: "inherit" },
);
child.on("exit", (code, signal) => process.exit(signal ? 1 : (code ?? 1)));
