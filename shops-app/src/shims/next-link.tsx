import { useNavigate } from 'react-router-dom';
import React from 'react';

interface LinkProps {
  href?: string;
  to?: string;
  children: React.ReactNode;
  className?: string;
  onClick?: (e: React.MouseEvent) => void;
  [key: string]: any;
}

const Link = React.forwardRef<HTMLAnchorElement, LinkProps>(
  ({ href, to, children, onClick, ...props }, ref) => {
    const navigate = useNavigate();
    const target = href ?? to ?? '/';

    const handleClick = (e: React.MouseEvent) => {
      e.preventDefault();
      onClick?.(e);
      navigate(target);
    };

    return (
      <a ref={ref} href={target} onClick={handleClick} {...props}>
        {children}
      </a>
    );
  }
);

Link.displayName = 'Link';

export default Link;
