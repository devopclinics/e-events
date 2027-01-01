export const DISPLAY_SCENE_GROUPS = [
  ['Event screens', [['welcome','Welcome'],['join','Join / QR'],['agenda','Agenda'],['break','Break'],['announcement','Announcement'],['countdown','Countdown']]],
  ['Activities & results', [['question','Question'],['responding','Voting'],['results','Current result'],['all_results','All results'],['survey_insights','Survey insights'],['correct_answer','Answer reveal'],['leaderboard','Leaderboard'],['team_battle','Teams'],['rating','Rating'],['feedback','Feedback'],['word_cloud','Word cloud'],['q_and_a','Q&A']]],
  ['Room & creative screens', [['room_pulse','Room pulse'],['ai_insight','AI insight'],['idea_galaxy','Idea galaxy'],['live_spectrum','Live spectrum'],['interactive_quadrant','Interactive quadrant'],['image_heatmap','Image heatmap'],['ranking_race','Ranking race'],['prediction_reveal','Prediction reveal'],['commitment_wall','Commitment wall'],['photo_mosaic','Photo mosaic'],['location_map','Location map'],['journey_recap','Journey recap'],['spotlight_wheel','Spotlight wheel']]],
  ['Messages & media', [['celebration','Celebrate'],['custom_message','Custom message'],['donation_tracker','Donation tracker'],['presentation','Presentation']]],
]
export const QUICK_DISPLAY_SCENES = DISPLAY_SCENE_GROUPS[0][1].slice(0,4)
export const ACTIVITY_DISPLAY_SCENES = new Set([...DISPLAY_SCENE_GROUPS[1][1].map(([id])=>id),'ai_insight','idea_galaxy','room_pulse','live_spectrum','interactive_quadrant','ranking_race','prediction_reveal'])
const SPEAKER_SCENES = new Set(['welcome','join','break','question','results','word_cloud','q_and_a','announcement'])
export function displaySceneReason(scene, activity, display, access = {}) {
  if (!access.control) return 'Presenter access is required'
  if (!display) return 'Choose a projector first'
  if (access.speaker && !SPEAKER_SCENES.has(scene)) return 'Organizer control is required'
  if (ACTIVITY_DISPLAY_SCENES.has(scene) && !activity) return 'Choose an activity first'
  if (ACTIVITY_DISPLAY_SCENES.has(scene) && activity.status === 'draft' && !activity.config?.simple_published_at) return 'Publish the selected activity first'
  if (scene === 'presentation' && !display.has_presentation) return 'Add a presentation in More tools first'
  if (scene === 'donation_tracker' && !display.has_donation) return 'Connect a Giving Hub in More tools first'
  return ''
}
