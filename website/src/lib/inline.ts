/**
 * Inline content formatter.
 *
 * Backticked `text` becomes an isolated Latin run. Plain words and brand names stay
 * <bdi dir="ltr">; code-like tokens (slash commands, filenames, identifiers with punctuation)
 * become <code dir="ltr"> so RTL text cannot reorder a leading slash to the end.
 * No other HTML is accepted, so content can never inject markup.
 */
const CODE_LIKE = /^[/@#]|[.\/\\_:=\-]/;

export function inline(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/`([^`]+)`/g, (_, value: string) =>
      CODE_LIKE.test(value) ? `<code dir="ltr">${value}</code>` : `<bdi dir="ltr">${value}</bdi>`,
    );
}
