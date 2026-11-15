/** Separate browser navigation boundary so tests never leave the fixture page. */
export function replaceWithPublisher(destination: string) {
  window.location.replace(destination);
}
