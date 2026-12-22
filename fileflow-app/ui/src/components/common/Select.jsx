import React, {Children, useState} from 'react';
import Dropdown from './Dropdown';
// Adapter for existing controlled selects, rendered with FileFlow's custom menu.
export default function Select({children,value,defaultValue,onChange,className='',disabled=false,...props}) {
  const options=Children.toArray(children).filter(React.isValidElement).map(child=>({value:String(child.props.value ?? child.props.children),label:child.props.children}));
  const [internal,setInternal]=useState(defaultValue ?? options[0]?.value ?? '');
  return <div className={`custom-select ${className}`} aria-disabled={disabled||undefined}>
    <Dropdown options={options} value={String(value ?? internal)} onChange={next=>{if(disabled)return;setInternal(next);onChange?.({target:{value:next},currentTarget:{value:next}});}} disabled={disabled} ariaLabel={props['aria-label']}/>
  </div>;
}
