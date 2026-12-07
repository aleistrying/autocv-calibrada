// ESLint flat config: recommended JS + TypeScript rules + React hooks rules.
import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "src/api/schema.d.ts", "test-results", "playwright-report"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
    plugins: { "react-hooks": reactHooks },
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "warn",
      // Architecture guard (docs/ARCHITECTURE.md "Where shared code lives"): the network goes through the
      // typed client, so auth, trace ids and error shapes are handled in one place.
      "no-restricted-globals": ["error", { name: "fetch", message: "Call the API through src/api/client.ts." }],
    },
  },
  {
    // The typed client is the one place allowed to call fetch.
    files: ["src/api/client.ts"],
    rules: { "no-restricted-globals": "off" },
  },
  {
    // Shared code never depends on a page: components, the API client, design tokens and helpers sit below pages.
    files: ["src/components/**", "src/api/**", "src/design/**", "src/format.ts", "src/lib/**"],
    rules: {
      "no-restricted-imports": ["error", {
        patterns: [{ group: ["**/pages/**", "../pages", "./pages"],
                     message: "Shared code must not import a page; move the helper to src/lib, format.ts or components/ui.tsx." }],
      }],
    },
  },
);
