// Vite serves `?raw` imports as strings; TypeScript needs the declaration.
declare module '*?raw' {
  const content: string;
  export default content;
}
