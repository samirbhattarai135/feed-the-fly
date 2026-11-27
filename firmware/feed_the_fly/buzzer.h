// Active buzzer: one click per MN9 spike.
#ifndef FTF_BUZZER_H
#define FTF_BUZZER_H

void buzzer_begin();
// High for this 1 ms batch if MN9 spiked in it, low otherwise. Never blocks.
void buzzer_set(bool on);

#endif
