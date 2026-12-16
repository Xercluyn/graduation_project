import { config } from "@vue/test-utils";

// ダイアログ (BaseModal) は本番では <Teleport to="body"> で body 直下に出す。
// テストでは部品の中にそのまま描画して、wrapper.find() で探せるようにする。
config.global.stubs = { ...config.global.stubs, teleport: true };
