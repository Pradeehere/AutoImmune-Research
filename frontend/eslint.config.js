// npm run lint. Errors only: unused or undefined names, hook mistakes, and markup that shuts keyboard or screen-reader users out.
import a11y from 'eslint-plugin-jsx-a11y';
import hooks from 'eslint-plugin-react-hooks';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist', 'node_modules', '.vite'] },
  ...tseslint.configs.recommended,
  a11y.flatConfigs.recommended,
  {
    files: ['**/*.{ts,tsx,js,mjs}'],
    plugins: { 'react-hooks': hooks },
    rules: {
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'error',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_', caughtErrors: 'none' }],
      'jsx-a11y/no-redundant-roles': ['error', { ul: ['list'] }],          // Safari drops list semantics without markers
      'jsx-a11y/no-noninteractive-tabindex': ['error', { roles: ['region'] }],   // a scroll area must take the focus
    },
  },
  {
    // Recorded data of unknown shape, checked where it is read; the tests feed it malformed values on purpose. The
    // navigation bar is a vendored visual component.
    files: ['src/types/evidence.ts', 'src/__tests__/**', 'src/pages/PipelineExplorer/**', 'src/components/ui/**'],
    rules: { '@typescript-eslint/no-explicit-any': 'off', 'jsx-a11y/no-noninteractive-element-interactions': 'off' },
  },
);
