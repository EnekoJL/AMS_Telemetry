// Answers that arrive late: only the last request may change the screen.
//   const isCurrent = requests.next(); await …; if (!isCurrent()) return;

export class Latest {
  #n = 0;

  /** Starts a request (or, with the result unused, drops the ones on their way). */
  next() {
    const mine = ++this.#n;
    return () => mine === this.#n;
  }
}
