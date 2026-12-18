// XIAO ESP32-S3. Native USB CDC on boot. GPIO numbers, not D labels.
#include <ESP_I2S.h>
I2SClass audio;
const int pins[]={4,6,2,1};
const char* rooms[]={"LIVING","KITCHEN","BEDROOM","MASTER"};
const int button=9;
int32_t stereo[160][2];
int16_t pcm[160];
bool ready=false, rec=false, down=false, raw=false, warning=false, streamMic=false;
uint32_t changed=0, started=0, alertAt=0, toneAt=0, lastPlay=0, renew=0;
String line;

void finishRec(bool cancel){
  if(rec) Serial.println(cancel?"REC_CANCEL":"REC_END");
  rec=false;
}
void outputBlock(){
  for(int i=0;i<160;i++)
    stereo[i][0]=stereo[i][1]=int32_t(pcm[i])*65536;
  audio.write((uint8_t*)stereo,sizeof stereo);
}
void command(String s){
  if(s=="PLAY"){
    size_t n=0;
    uint32_t t=millis();
    while(n<sizeof pcm && millis()-t<500){
      int c=Serial.read();
      if(c>=0) ((uint8_t*)pcm)[n++]=c;
      else delay(1);
    }
    if(n!=sizeof pcm || !ready) Serial.println("PLAY_ERROR");
    else if(warning || rec) Serial.println("PLAY_BUSY");
    else { outputBlock(); lastPlay=millis(); Serial.println("PLAY_OK"); }
    return;
  }
  if(s=="PING"){ Serial.println("PONG"); return; }
  if(s=="WAKE_ON"){
    streamMic=ready; renew=millis();
    Serial.println(ready?"WAKE_READY":"ERROR:AUDIO"); return;
  }
  if(s=="WAKE_OFF"){streamMic=false; return;}
  if(s=="ALERT_ON"){
    if(!warning) toneAt=millis();
    warning=true; alertAt=millis(); finishRec(true); return;
  }
  if(s=="ALERT_OFF"){warning=false; return;}
  bool on=s.endsWith("_ON");
  if(!on && !s.endsWith("_OFF")) return;
  String room=s.substring(0,s.lastIndexOf('_'));
  bool found=false;
  for(int i=0;i<4;i++) if(room=="ALL" || room==rooms[i]){
    digitalWrite(pins[i],on?HIGH:LOW); found=true;
  }
  if(found) {Serial.print("OK:"); Serial.println(s);}
}
void setup(){
  for(int p:pins){pinMode(p,OUTPUT);digitalWrite(p,LOW);}
  pinMode(button,INPUT_PULLUP);
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  audio.setPins(3,7,5,8);
  ready=audio.begin(I2S_MODE_STD,16000,I2S_DATA_BIT_WIDTH_32BIT,I2S_SLOT_MODE_STEREO);
}
void loop(){
  while(Serial.available()){
    int c=Serial.read();
    if(c=='\n'){command(line);line="";}
    else if(c>=32 && c<=126 && line.length()<40) line+=char(c);
  }
  uint32_t now=millis();
  if(now-renew>12000 || !Serial) streamMic=false;
  if(now-alertAt>3500) warning=false;
  bool b=digitalRead(button)==LOW;
  if(raw!=b){raw=b;changed=now;}
  if(raw!=down && now-changed>=30){
    down=raw;
    if(down && ready && !warning && Serial){
      started=now;rec=true;Serial.println("REC_START");
    }else finishRec(false);
  }
  if(rec && now-started>=6000) finishRec(false);
  if(!ready){delay(2);return;}
  if(warning){
    bool sound=((now-toneAt)/300)%2==0;
    for(int i=0;i<160;i++) pcm[i]=sound?((i%16<8)?9000:-9000):0;
    outputBlock();lastPlay=millis();return;
  }
  if(!rec && now-lastPlay<100){delay(1);return;}
  if(audio.readBytes((char*)stereo,sizeof stereo)!=sizeof stereo){finishRec(true);return;}
  if((rec || streamMic) && Serial){
    for(int i=0;i<160;i++){
      int32_t x=(stereo[i][0]>>16)*8;
      pcm[i]=x>32767?32767:(x< -32768?-32768:x);
    }
    Serial.println(rec?"AUDIO:320":"IDLE:320");
    Serial.write((uint8_t*)pcm,sizeof pcm);
  }
}
