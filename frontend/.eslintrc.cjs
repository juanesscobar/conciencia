/* ESLint config for the Conciencia frontend (Vite + React + TypeScript).
 *
 * Added in v0.6.1: package.json declared `eslint` + the TS/react plugins and a
 * `lint` script, but no configuration file existed in the repository, so
 * `npm run lint` failed with "ESLint couldn't find a configuration file"
 * (exit code 2). This restores the standard Vite React-TS setup.
 */
module.exports = {
  root: true,
  env: { browser: true, es2020: true, node: true },
  extends: [
    "eslint:recommended",
    "plugin:@typescript-eslint/recommended",
    "plugin:react-hooks/recommended",
  ],
  ignorePatterns: ["dist", "node_modules", ".eslintrc.cjs"],
  parser: "@typescript-eslint/parser",
  plugins: ["react-refresh"],
  rules: {
    "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
    "@typescript-eslint/no-explicit-any": "warn",
    "@typescript-eslint/no-unused-vars": ["warn", { argsIgnorePattern: "^_" }],
  },
};
