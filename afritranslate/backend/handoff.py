"""Only inject the same-origin navigation module into the two workspace landing pages."""
import re
class WorkspaceBridge:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope.get('method')!='GET' or scope.get('path') not in ('/','/raymuz','/raymuz/'):
            return await self.app(scope,receive,send)
        headers=[x for x in scope['headers'] if x[0].lower()!=b'accept-encoding']
        scope={**scope,'headers':headers+[(b'accept-encoding',b'identity')]}
        start=None
        parts=bytearray()
        async def inject(message):
            nonlocal start
            if message['type']=='http.response.start':
                h=dict(message['headers'])
                if message['status']==200 and b'text/html' in h.get(b'content-type',b'') and b'content-encoding' not in h:
                    start=message
                    return
            if start and message['type']=='http.response.body':
                parts.extend(message.get('body',b''))
                if len(parts)>12*1024**2:
                    await send(start)
                    start=None
                    return await send({**message,'body':bytes(parts)})
                if message.get('more_body'):return
                tag=b'<script defer src="/afritranslate/bridge.js"></script>'
                body=bytes(parts)
                pos=body.lower().rfind(b'</body>')
                if pos>=0 and tag not in body:body=body[:pos]+tag+body[pos:]
                h=[(k,v) for k,v in start['headers'] if k.lower() not in (b'content-length',b'etag',b'content-md5')]
                await send({**start,'headers':h+[(b'content-length',str(len(body)).encode())]})
                return await send({**message,'body':body})
            await send(message)
        await self.app(scope,receive,inject)
