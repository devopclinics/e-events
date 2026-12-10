import {juniorCan} from '../utils/juniorPermissions'
import SingleChild from './JuniorSingleChildMessages'
import Broadcast from './JuniorBroadcastMessages'
export default function JuniorQuickMessages(props){return juniorCan(props.config,'messages')||juniorCan(props.config,'volunteers')?<Broadcast {...props}/>:<SingleChild {...props}/>}
