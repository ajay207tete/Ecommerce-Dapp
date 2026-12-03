// TON libraries expect Buffer, which Create React App does not provide.
import { Buffer } from 'buffer';

window.Buffer = window.Buffer || Buffer;