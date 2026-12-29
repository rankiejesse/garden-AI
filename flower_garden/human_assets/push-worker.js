self.addEventListener('push',event=>{
  const data=event.data?.json();
  if(!data)return;
  event.waitUntil(self.registration.showNotification(data.title,{
    body:data.body,tag:'garden-'+data.id,data:{url:data.url}
  }));
});
self.addEventListener('notificationclick',event=>{
  event.notification.close();
  const requested=event.notification.data?.url;
  const target=['/garden?mode=solo','/notifications'].includes(requested)?requested:'/garden';
  event.waitUntil(self.clients.openWindow(target));
});
