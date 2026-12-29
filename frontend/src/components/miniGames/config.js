import { lazyRetry as lazy } from "@/lib/lazyRetry";
import BaccaratHunt from "./BaccaratHunt";
import PackingChallenge from "../shoug2/PackingChallenge";

const ShoppingBalance = lazy(() => import("./shoppingBalance/ShoppingBalance"));

const PlotTwist = lazy(() => import("../plotTwist/PlotTwist"));

const EmojiRooftop = lazy(() => import("../emojiRooftop/EmojiRooftop"));

const LetterTV = lazy(() => import("../letterTv/LetterTV"));

const LetterChallenge = lazy(() => import("../letterChallenge/LetterChallenge"));

const ClockRace = lazy(() => import("../clockRace/ClockRace"));

const DordorCup = lazy(() => import("../cup/Cup"));

const TikTokMemory = lazy(() => import("../tiktokMemory/TikTokMemory"));

const BaccaratAdventureEntry = lazy(() => import("../baccaratAdventure/BaccaratAdventureEntry"));

// Rollback switch: set to false and "The Baccarat Hunt" card opens the classic
// one-screen game again. The classic stays reachable at /mini-games/baccarat-classic.
export const BACCARAT_ADVENTURE_ENABLED = true;

export const miniGames = [
  // One tournament made of the five games below it: لحّق, TikTok Memory, Letter TV, Letter Challenge, Emoji.
  { id: "dordor-cup", name: "Dordor Cup · كأس دور دور", lang: "ar", play: "العب", description: "بطولة وحدة من خمس جولات، والنقاط تتجمع من أول سؤال لآخر سؤال. محد يطلع، واللي يجمع أكثر ياخذ الكأس. من ٢ إلى ١٢ لاعب، عربي أو إنجليزي.", component: DordorCup },
  BACCARAT_ADVENTURE_ENABLED
    ? { id: "baccarat-hunt", name: "The Baccarat Hunt", description: "Golden hour at Bicester Village. Play together: steer Shoug, dodge Sharifa, find Shaheen's perfume.", component: BaccaratAdventureEntry }
    : { id: "baccarat-hunt", name: "The Baccarat Hunt", description: "Find the perfume before time runs out in Bicester Village.", component: BaccaratHunt },
  // The same hunt, fully in Kuwaiti Arabic. Rooms made here play in Arabic on every phone.
  ...(BACCARAT_ADVENTURE_ENABLED ? [{ id: "attar-shaheen", name: "عطر شاهين", lang: "ar", play: "العب", description: "العصرية في بيستر فيليج. امشوا مع شوق، لا تردون على شريفة، ولقوا عطر أم شاهين.", component: BaccaratAdventureEntry, props: { lang: "ar" } }] : []),
  { id: "packing-challenge", name: "The Packing Challenge", description: "Memorise the list and grab your essentials from the airport belt.", component: PackingChallenge },
  { id: "shopping-balance", name: "Shopping Balance", description: "Oxford Street, too many bags. When Shoug tips, tap the other way. Survive 45 seconds.", component: ShoppingBalance },
  { id: "emoji-rooftop", name: "Emoji Rooftop", description: "Night rooftop, party table, one tablet going around. Guess the movie, country or food from the emojis and shout it out. English or Arabic. Play alone or mirror it on every phone.", component: EmojiRooftop },
  { id: "plot-twist", name: "PLOT TWIST", description: "Experimental · A sunset rooftop, your friends, and one ridiculous story. Story Time or Word Trap, in English or Arabic. 2–8 players.", component: PlotTwist },
  { id: "letter-tv", name: "Letter TV", description: "Two retro TVs, two random letters. Shout an answer first. Play on one phone, or open a room so every phone shows the same letters.", component: LetterTV },
  { id: "letter-challenge", name: "Letter Challenge", description: "One letter, a run of categories. Shout an answer that starts with the letter; the host taps NEXT for the next one.", component: LetterChallenge },
  // 1-12 players race through the same 20 quick tasks; first full clock wins. Arabic first.
  { id: "clock-race", name: "لحّق", lang: "ar", play: "العب", description: "٢٠ مهمة سريعة على تلفوناتكم كلكم. شوفوا ساعات بعض تتعبى، وأول واحد يكمّل ساعته يفوز. من ١ إلى ١٢ لاعب.", component: ClockRace },
  // One player draws a word every 3 seconds while everyone watches, then calls them back in order.
  { id: "tiktok-memory", name: "TikTok Memory", description: "A new word every 3 seconds. Draw it, then call them all back in order from your drawings while everyone watches. One player at a time, the host judges. 9, 12, 15 or 20 words. Or play the second mode, I draw, you guess: one draws, everyone races to guess, 3 players or more. English or Arabic.", component: TikTokMemory },
  { id: "baccarat-classic", name: "The Baccarat Hunt: Classic", description: "The original one-screen perfume dash.", component: BaccaratHunt, hidden: true },
];
