// Illustrated avatars anyone can pick. Original SVGs drawn for SiteOps.
// The keys must match PRESETS in backend/app/services/avatars.py.
import bear from "./bear.svg";
import bunny from "./bunny.svg";
import cat from "./cat.svg";
import chick from "./chick.svg";
import dog from "./dog.svg";
import fox from "./fox.svg";
import frog from "./frog.svg";
import koala from "./koala.svg";
import owl from "./owl.svg";
import panda from "./panda.svg";
import penguin from "./penguin.svg";
import tiger from "./tiger.svg";

export const AVATAR_PRESETS = [
  ["cat", "Cat", cat], ["dog", "Dog", dog], ["panda", "Panda", panda], ["fox", "Fox", fox],
  ["bunny", "Bunny", bunny], ["bear", "Bear", bear], ["koala", "Koala", koala], ["penguin", "Penguin", penguin],
  ["frog", "Frog", frog], ["owl", "Owl", owl], ["tiger", "Tiger", tiger], ["chick", "Chick", chick],
];
export const PRESET_URL = Object.fromEntries(AVATAR_PRESETS.map(([key, , url]) => [key, url]));
