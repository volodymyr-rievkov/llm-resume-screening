interface QuoteTextProps<Place> {
  text: string;
  /** The tooltip of the button. */
  title: string;
  /** Where the quote is in its source, when that is known. */
  place?: Place | null;
  /** The background, which depends on what is behind. */
  className: string;
  onShow: (place: Place) => void;
}

/** A quote that leads to its place in the source, or plain text without a place. */
export function QuoteText<Place>({ text, title, place, className, onShow }: QuoteTextProps<Place>) {
  const quoted = `"${text}"`;
  const look = `block w-full rounded-md px-3 py-2 wrap-anywhere ${className}`;
  if (!place) return <span className={look}>{quoted}</span>;
  return (
    <button
      type="button"
      className={`${look} cursor-pointer text-left hover:bg-accent-soft`}
      title={title}
      onClick={() => onShow(place)}
    >
      {quoted}
    </button>
  );
}
