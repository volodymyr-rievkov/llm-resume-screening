/** An answer that waits until `release` is called. */
export function holdAnswer(answer: () => Response) {
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  return {
    answer: async () => {
      await held;
      return answer();
    },
    release: () => release(),
  };
}
