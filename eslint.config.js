import js from '@eslint/js';
import globals from 'globals';

export default [
  {ignores: ['node_modules/**', 'dist/**', 'build/**', '.local/**', 'test-results/**']},
  js.configs.recommended,
  {files: ['src/mobocam/web/*.js', 'tests/browser/*.js'], languageOptions: {globals: globals.browser}},
  {files: ['*.config.js'], languageOptions: {globals: globals.node}},
  {files: ['tools/*.cjs'], languageOptions: {sourceType: 'commonjs', globals: globals.node}}
];
