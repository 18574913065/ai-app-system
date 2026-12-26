<script setup lang="ts">
import { useRouter } from "vue-router";
import { message } from "@/utils/message";
import { loginRules } from "./utils/rule";
import { defaultDemoAccount, getDemoAccount } from "@/utils/demoAccounts";
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { debounce } from "@pureadmin/utils";
import { useNav } from "@/layout/hooks/useNav";
import { useEventListener } from "@vueuse/core";
import type { FormInstance } from "element-plus";
import { useLayout } from "@/layout/hooks/useLayout";
import { useUserStoreHook } from "@/store/modules/user";
import { useAiChatStoreHook } from "@/store/modules/aiChat";
import { initRouter, getTopMenu } from "@/router/utils";
import LoginBackdrop from "./components/LoginBackdrop.vue";
import { BrandLogo, illustration } from "./utils/static";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useDataThemeChange } from "@/layout/hooks/useDataThemeChange";

import dayIcon from "@/assets/svg/day.svg?component";
import darkIcon from "@/assets/svg/dark.svg?component";
import Lock from "~icons/ri/lock-fill";
import User from "~icons/ri/user-3-fill";

defineOptions({
  name: "Login"
});

const router = useRouter();
const loading = ref(false);
const disabled = ref(false);
const ruleFormRef = ref<FormInstance>();

const { initStorage } = useLayout();
initStorage();

const { dataTheme, overallStyle, dataThemeChange } = useDataThemeChange();
dataThemeChange(overallStyle.value);
const { title } = useNav();

const ruleForm = reactive({
  username: defaultDemoAccount.username,
  password: defaultDemoAccount.password
});

const demoAccountOptions = [
  { key: "admin", label: "管理员登录" },
  { key: "common", label: "普通用户登录" }
] as const;

function quickLogin(key: "admin" | "common") {
  if (loading.value || disabled.value) return;
  const account = getDemoAccount(key);
  ruleForm.username = account.username;
  ruleForm.password = account.password;
  void onLogin(ruleFormRef.value);
}

const onLogin = async (formEl: FormInstance | undefined) => {
  if (!formEl) return;
  await formEl.validate(valid => {
    if (valid) {
      loading.value = true;
      useUserStoreHook()
        .loginByUsername({
          username: ruleForm.username,
          password: ruleForm.password
        })
        .then(res => {
          if (res.success) {
            // 登录成功先清空上一个账号残留的 AI 会话状态
            useAiChatStoreHook().$reset();
            // 获取后端路由
            return initRouter().then(() => {
              disabled.value = true;
              router
                .push(getTopMenu(true).path)
                .then(() => {
                  message("登录成功", { type: "success" });
                })
                .finally(() => (disabled.value = false));
            });
          } else {
            message("登录失败", { type: "error" });
          }
        })
        .finally(() => (loading.value = false));
    }
  });
};

const immediateDebounce: any = debounce(
  formRef => onLogin(formRef),
  1000,
  true
);

useEventListener(document, "keydown", ({ code }) => {
  if (
    ["Enter", "NumpadEnter"].includes(code) &&
    !disabled.value &&
    !loading.value
  )
    immediateDebounce(ruleFormRef.value);
});

const stageRef = ref<HTMLDivElement | null>(null);
let parallaxRaf = 0;
let targetX = 0;
let targetY = 0;
let currentX = 0;
let currentY = 0;

function renderParallax() {
  currentX += (targetX - currentX) * 0.08;
  currentY += (targetY - currentY) * 0.08;
  const stage = stageRef.value;
  if (stage) {
    stage.style.setProperty("--parallax-x", `${(currentX * 6).toFixed(2)}px`);
    stage.style.setProperty("--parallax-y", `${(currentY * 5).toFixed(2)}px`);
    stage.style.setProperty(
      "--parallax-rotate",
      `${(currentX * 0.6).toFixed(2)}deg`
    );
  }
  if (
    Math.abs(targetX - currentX) > 0.002 ||
    Math.abs(targetY - currentY) > 0.002
  ) {
    parallaxRaf = requestAnimationFrame(renderParallax);
  } else {
    parallaxRaf = 0;
  }
}

function onParallaxMove(event: PointerEvent) {
  if (event.pointerType !== "mouse") return;
  targetX = (event.clientX / window.innerWidth - 0.5) * 2;
  targetY = (event.clientY / window.innerHeight - 0.5) * 2;
  if (!parallaxRaf) parallaxRaf = requestAnimationFrame(renderParallax);
}

onMounted(() => {
  const enabled =
    window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (enabled) {
    window.addEventListener("pointermove", onParallaxMove, { passive: true });
  }
});

onBeforeUnmount(() => {
  window.removeEventListener("pointermove", onParallaxMove);
  if (parallaxRaf) cancelAnimationFrame(parallaxRaf);
});
</script>

<template>
  <div class="login-page" :class="{ 'login-page--dark': dataTheme }">
    <LoginBackdrop :dark="dataTheme" />
    <div class="login-theme-toggle">
      <el-switch
        v-model="dataTheme"
        inline-prompt
        :active-icon="dayIcon"
        :inactive-icon="darkIcon"
        @change="dataThemeChange"
      />
    </div>

    <div class="login-container">
      <div class="login-visual" aria-hidden="true">
        <div ref="stageRef" class="illustration-stage">
          <img
            :src="illustration"
            class="illustration"
            alt=""
            draggable="false"
          />
        </div>
      </div>

      <div class="login-box">
        <div class="login-form">
          <div class="brand login-reveal" style="

--delay: 140ms">
            <div class="brand-mark">
              <BrandLogo class="brand-logo" />
            </div>
            <h2 class="brand-title">{{ title }}</h2>
          </div>

          <el-form
            ref="ruleFormRef"
            :model="ruleForm"
            :rules="loginRules"
            size="large"
          >
            <el-form-item
              class="login-reveal"
              style="

--delay: 220ms"
              :rules="[
                {
                  required: true,
                  message: '请输入账号',
                  trigger: 'blur'
                }
              ]"
              prop="username"
            >
              <el-input
                v-model="ruleForm.username"
                clearable
                placeholder="账号"
                :prefix-icon="useRenderIcon(User)"
              />
            </el-form-item>

            <el-form-item
              class="login-reveal"
              style="

--delay: 280ms"
              prop="password"
            >
              <el-input
                v-model="ruleForm.password"
                clearable
                show-password
                placeholder="密码"
                :prefix-icon="useRenderIcon(Lock)"
              />
            </el-form-item>

            <div class="login-reveal" style="

--delay: 340ms">
              <el-button
                class="login-submit"
                size="default"
                type="primary"
                :loading="loading"
                :disabled="disabled"
                @click="onLogin(ruleFormRef)"
              >
                登录
              </el-button>
            </div>

            <div class="login-reveal" style="

--delay: 400ms">
              <el-divider class="login-divider">
                <span class="login-divider-text">或</span>
              </el-divider>
              <div class="demo-actions">
                <el-button
                  v-for="item in demoAccountOptions"
                  :key="item.key"
                  class="demo-button"
                  :disabled="loading || disabled"
                  @click="quickLogin(item.key)"
                >
                  {{ item.label }}
                </el-button>
              </div>
            </div>
          </el-form>
        </div>
      </div>
    </div>
  </div>
</template>

<style src="@/style/login.css"></style>

<style lang="scss" scoped>
:deep(.el-input-group__append, .el-input-group__prepend) {
  padding: 0;
}
</style>
