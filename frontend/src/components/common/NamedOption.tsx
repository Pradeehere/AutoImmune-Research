import React from 'react';

/** A filter value that the address names but the list of choices lacks. Without it the select would show "All" above an empty list. */
export const NamedOption: React.FC<{ value: string; known: string[] }> = ({ value, known }) => (
  value === '' || known.includes(value) ? null : <option value={value}>{value}</option>
);
