// Clock, 1 ms tick, microsecond delay, GPIO helpers, buzzer, backlight PWM and encoder polling.
#include "stm32f2xx.h"
#include "board.h"
#include "hw.h"

#define CPU_HZ 120000000u  // SetSysClock: 8 MHz / 8 * 240 / 2
#define APB1_TIMER_HZ 60000000u  // APB1 = 30 MHz, timers on APB1 run at x2

static volatile uint32_t ms_ticks;
static volatile uint16_t beep_left;
static volatile int enc_count;
static volatile uint8_t enc_prev;
static volatile uint8_t btn_filter;   // debounce shift register
static volatile bool btn_state;

static GPIO_TypeDef * const ports[] = {GPIOA, GPIOB, GPIOC, GPIOD, GPIOE};

// Startup code calls SystemInit before main; clocks are set in hw_init instead.
void SystemInit(void) {}

static void backlight_init(void)
{
  // TIM4 CH1 on PD12 (AF2), 20 kHz so the backlight driver never whines
  RCC->APB1ENR |= RCC_APB1ENR_TIM4EN;
  TIM4->PSC = 0;
  TIM4->ARR = APB1_TIMER_HZ / 20000 - 1;        // 2999
  TIM4->CCR1 = 0;
  TIM4->CCMR1 = (6u << 4) | TIM_CCMR1_OC1PE;    // PWM mode 1, preload
  TIM4->CCER = TIM_CCER_CC1E;
  TIM4->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;
  TIM4->EGR = TIM_EGR_UG;
  gpio_mode(PIN_LCD_LED, GPIO_AF, 2);
}

void backlight_set(int pct)
{
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  // perceptual curve: 30 % setting is clearly dimmer than full but still readable indoors
  uint32_t duty = (uint32_t)pct * pct * (TIM4->ARR + 1) / 10000;
  TIM4->CCR1 = duty;
}

void hw_init(void)
{
  __disable_irq();  // the bootloader may leave interrupts on; vectors move below
  SystemClockInit();       // HSE 8 MHz -> 120 MHz (CMSIS system_stm32f2xx.c, PLL_M = HSE/1MHz)
  SCB->VTOR = 0x08008000;  // app vector table, after the BTT bootloader

  RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIOCEN |
                  RCC_AHB1ENR_GPIODEN | RCC_AHB1ENR_GPIOEEN;
  NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);

  // DWT cycle counter for delay_us
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CYCCNT = 0;
  DWT->CTRL |= 1;

  gpio_set(PIN_W25Q_CS, 1);
  gpio_mode(PIN_W25Q_CS, GPIO_OUT, 0);
  gpio_set(PIN_BUZZER, 0);
  gpio_mode(PIN_BUZZER, GPIO_OUT, 0);

  gpio_mode(PIN_ENC_A, GPIO_IN_PU, 0);
  gpio_mode(PIN_ENC_B, GPIO_IN_PU, 0);
  gpio_mode(PIN_ENC_BTN, GPIO_IN_PU, 0);
  enc_prev = (gpio_get(PIN_ENC_A) << 1) | gpio_get(PIN_ENC_B);

  backlight_init();

  SysTick_Config(CPU_HZ / 1000);
  NVIC_SetPriority(SysTick_IRQn, 3);
  __enable_irq();
}

// Quadrature decode: index = (prev << 2) | now; +1/-1 on valid transitions, 0 on bounce/skip.
static const int8_t qtab[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};

void SysTick_Handler(void)
{
  ms_ticks++;
  if (beep_left) {
    beep_left--;
    gpio_set(PIN_BUZZER, beep_left & 1);  // 500 Hz square wave
  }
  uint8_t now = (gpio_get(PIN_ENC_A) << 1) | gpio_get(PIN_ENC_B);
  enc_count += qtab[(enc_prev << 2) | now];
  enc_prev = now;
  // button: 8 ms of agreement before the state changes (active low)
  btn_filter = (btn_filter << 1) | (gpio_get(PIN_ENC_BTN) ? 0 : 1);
  if (btn_filter == 0xFF) btn_state = true;
  else if (btn_filter == 0x00) btn_state = false;
}

int encoder_read(bool * button)
{
  __disable_irq();
  int c = enc_count;
  int detents = c / 4;          // 4 transitions per detent on the usual EC11
  enc_count = c - detents * 4;  // keep the remainder
  bool b = btn_state;
  __enable_irq();
  if (button) *button = b;
  return detents;
}

uint32_t millis(void) { return ms_ticks; }

void delay_us(uint32_t us)
{
  uint32_t start = DWT->CYCCNT;
  uint32_t cycles = us * (CPU_HZ / 1000000);
  while ((DWT->CYCCNT - start) < cycles) {}
}

void delay_ms(uint32_t ms)
{
  uint32_t start = ms_ticks;
  while ((ms_ticks - start) < ms) {}
}

void beep(uint16_t ms) { beep_left = ms; }

void gpio_mode(uint8_t pin, uint8_t mode, uint8_t af)
{
  GPIO_TypeDef * p = ports[pin >> 4];
  uint32_t n = pin & 15;
  uint32_t moder = (mode == GPIO_OUT) ? 1 : (mode == GPIO_AF) ? 2 : 0;
  p->MODER = (p->MODER & ~(3u << (n * 2))) | (moder << (n * 2));
  p->OSPEEDR |= (3u << (n * 2));  // 100 MHz
  p->OTYPER &= ~(1u << n);        // push-pull
  p->PUPDR = (p->PUPDR & ~(3u << (n * 2))) | ((mode == GPIO_IN_PU ? 1u : 0u) << (n * 2));
  if (mode == GPIO_AF) {
    volatile uint32_t * afr = &p->AFR[n >> 3];
    *afr = (*afr & ~(15u << ((n & 7) * 4))) | ((uint32_t)af << ((n & 7) * 4));
  }
}

void gpio_set(uint8_t pin, bool level)
{
  GPIO_TypeDef * p = ports[pin >> 4];
  if (level) p->BSRRL = 1u << (pin & 15);
  else       p->BSRRH = 1u << (pin & 15);
}

bool gpio_get(uint8_t pin)
{
  return (ports[pin >> 4]->IDR >> (pin & 15)) & 1;
}
