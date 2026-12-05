import React from 'react';
import Markdown from 'react-markdown';
import remarkBreaks from 'remark-breaks';
import remarkGfm from 'remark-gfm';

const plugins = [remarkGfm, remarkBreaks];
const components = {
  a: ({ href, children }) => /^https?:\/\//i.test(href || '')
    ? <a href={href} target="_blank" rel="noreferrer">{children}</a>
    : <span>{children}</span>,
};

export default function AssistantMarkdown({ children }) {
  if (!children) return null;
  return <div className="assistant-markdown">
    <Markdown remarkPlugins={plugins} components={components} skipHtml disallowedElements={['img']}>
      {children}
    </Markdown>
  </div>;
}
